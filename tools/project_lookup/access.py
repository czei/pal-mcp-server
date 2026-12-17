"""
Which project files may be shown to an outside reviewer.

Two rules apply to every file, whether the caller listed it or the reviewer asked for it: files
with names used for secrets are refused, and so are files that contain a recognizable key.

Files the reviewer asks for must also be ones git tracks or would track, inside the project.
"""

import logging
import os
import re
import stat
import subprocess
from collections.abc import Iterable, Iterator
from fnmatch import fnmatch
from pathlib import Path, PurePath
from typing import Optional

logger = logging.getLogger(__name__)

MAX_FILE_BYTES = 5_000_000

_SECRET_FOLDERS = {".ssh", ".aws", ".gnupg", ".docker", ".kube"}
_SAFE_NAMES = ("*.example", "*.sample", "*.template", "*.pub")
_SECRET_NAMES = (
    ".env",
    ".env.*",
    "*.env",
    ".envrc",
    ".netrc",
    "_netrc",
    ".npmrc",
    ".pypirc",
    ".pgpass",
    ".htpasswd",
    ".git-credentials",
    ".dockercfg",
    "*.pem",
    "*.key",
    "*.p8",
    "*.p12",
    "*.crt",
    "*.cer",
    "*.der",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "*.ppk",
    "*.kdbx",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "*.tfstate",
    "*.tfstate.*",
    "*.tfvars",
    "credentials",
    "service-account*.json",
    *(f"{stem}.{ext}" for stem in ("credentials", "secrets") for ext in ("json", "yaml", "yml", "toml", "ini", "csv")),
)

_SECRET_TEXT = re.compile(
    r"""
      -----BEGIN\ (?:[A-Z]+\ )*PRIVATE\ KEY(?:\ BLOCK)?-----
    | \bsk-(?:or-v1-)?[0-9a-f]{32,}                                              # OpenRouter, DeepSeek
    | \bsk-(?P<mixed>[\w-]{32,})                                                # OpenAI, Anthropic
    | \bxai-[A-Za-z0-9]{40,}
    | \bAIza[\w-]{35}                                                            # Google
    | \b(?:AKIA|ASIA)[0-9A-Z]{16}\b                                              # AWS
    | \bgh[pousr]_[A-Za-z0-9]{36,} | \bgithub_pat_\w{50,}
    | \bxox[abeprs]-[A-Za-z0-9-]{20,}                                            # Slack
    """,
    re.VERBOSE,
)


def is_secret_name(path) -> bool:
    """True if the file's name, or a folder it sits in, is one used for secrets."""
    parts = [part.lower() for part in PurePath(path).parts]
    if not parts:
        return False
    if _SECRET_FOLDERS.intersection(parts[:-1]):
        return True
    name = parts[-1]
    if any(fnmatch(name, pattern) for pattern in _SAFE_NAMES):
        return False
    return any(fnmatch(name, pattern) for pattern in _SECRET_NAMES)


def contains_secret(text: str) -> bool:
    """True if the text holds a private key or an API key in a well-known format.

    This cannot recognize an ordinary password.
    """
    for match in _SECRET_TEXT.finditer(text):
        # Real keys mix digits and both cases. Checked here, because lookaheads would scan the same
        # text over and over in a crafted file
        mixed = match["mixed"]
        if mixed is None or all(re.search(kind, mixed) for kind in ("[0-9]", "[a-z]", "[A-Z]")):
            return True
    return False


class Unreadable(Exception):
    """A file that cannot be shown to a reviewer. The message says why."""


def read_bytes(path: Path) -> bytes:
    """Read a regular file of reasonable size.

    Raises:
        Unreadable: The file is missing, too large or not a regular file.
    """
    # Without O_NONBLOCK, opening a named pipe would wait for someone to write to it
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        descriptor = os.open(path, flags)
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise Unreadable("is not a regular file")
            with open(descriptor, "rb", closefd=False) as f:
                original = f.read(MAX_FILE_BYTES + 1)
        finally:
            os.close(descriptor)
    except FileNotFoundError:
        raise Unreadable("was not found") from None
    except OSError as error:
        raise Unreadable(f"could not be read ({type(error).__name__})") from None
    if len(original) > MAX_FILE_BYTES:
        raise Unreadable("is too large")
    return original


def decode(original: bytes) -> str:
    """Turn a file's bytes into text that may be shown to a reviewer.

    Raises:
        Unreadable: The file is not text, or holds a recognizable key.
    """
    if b"\x00" in original:
        raise Unreadable("is not a text file")
    text = original.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    if contains_secret(text):
        raise Unreadable("contains what looks like a secret key")
    return text


class ProjectAccess:
    """Read-only access to one project. The list of files is fixed when the review starts."""

    def __init__(self, root: Path, allowed: set[str]):
        self.root = root
        self._allowed = allowed

    @classmethod
    def for_document(cls, document: str) -> Optional["ProjectAccess"]:
        """Access to the git project that holds a document, or None if there is none."""
        folder = Path(document)
        try:
            resolved = folder.resolve()
            folder = resolved.parent
            root = _root_of(folder)
            if _leads_elsewhere(Path(document), root):
                logger.info("No file lookups: %s is a link from one project into another", document)
                return None
            if root in (Path.home().resolve(), Path(root.anchor)) or not resolved.is_relative_to(root):
                logger.info("No file lookups: %s is not a project folder around %s", root, resolved)
                return None
            # --cached lists ignored files too, if they were added anyway, so take those out again
            listed = _names(root, "--cached", "--others", "--exclude-standard")
            ignored = _names(root, "--cached", "--ignored", "--exclude-standard")
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            logger.info("No file lookups: %s is not in a git project (%s)", folder, type(error).__name__)
            return None
        return cls(root, {name for name in listed - ignored if not is_secret_name(name)})

    @classmethod
    def for_files(cls, paths: Iterable[str]) -> Optional["ProjectAccess"]:
        """Access to the git project that holds all these files and folders, or None if no single one does."""
        access, checked = None, set()
        for path in map(Path, paths):
            try:
                if access is None:
                    # For a folder, any name in it will do: only where it would be matters
                    access = cls.for_document(str(path / "_" if path.is_dir() else path))
                    if access is None:
                        return None
                folder = path.resolve() if path.is_dir() else path.resolve().parent
                if folder not in checked and _root_of(folder) != access.root or _leads_elsewhere(path, access.root):
                    logger.info("No file lookups: the files come from more than one project")
                    return None
                checked.add(folder)
            except (OSError, RuntimeError, subprocess.SubprocessError):
                return None
        return access

    def files(self) -> Iterator[str]:
        """Names of the files that may be opened, as far as can be told without opening them."""
        return (name for name in sorted(self._allowed) if self._locate(name))

    def read(self, path: str) -> Optional[str]:
        """A file's text, or None if it may not be opened or does not exist."""
        location = self._locate(path)
        if location is None:
            return None
        try:
            return decode(read_bytes(location))
        except Unreadable:
            return None

    def name_of(self, path: str) -> Optional[str]:
        """A path as the project names it: relative to the root, without '..' or '.'.

        None if it points outside. Says nothing about whether the file may be opened.
        """
        if not path or "\x00" in path:
            return None
        name = os.path.normpath(os.path.join(self.root, path))
        try:
            return Path(name).relative_to(self.root).as_posix()
        except ValueError:
            return None

    def exists(self, path: str) -> bool:
        """Whether there is anything at a path. For the user's report, never for the reviewer."""
        return bool(path) and "\x00" not in path and os.path.lexists(os.path.join(self.root, path))

    def _locate(self, path: str) -> Optional[Path]:
        """The real file behind a path, if it may be opened. Links are followed now, not trusted from before."""
        name = self.name_of(path)
        if name not in self._allowed:
            return None
        try:
            location = (self.root / name).resolve(strict=True)
            real_name = location.relative_to(self.root).as_posix()
        except (OSError, ValueError, RuntimeError):
            return None
        return location if real_name in self._allowed else None


def _root_of(folder: Path) -> Path:
    return Path(os.fsdecode(_git(folder, "rev-parse", "--show-toplevel")).rstrip("\n")).resolve()


def _leads_elsewhere(path: Path, root: Path) -> bool:
    """Whether a path goes through a link that sits in another project than the one it ends in.

    Whoever asked for the review named a file of the project with the link, and only meant to open that one.
    """
    for part in (path, *path.parents):
        if part.is_symlink():
            try:
                if _root_of(part.parent) != root:
                    return True
            except subprocess.SubprocessError:
                continue  # The link is in no project, such as /tmp on a Mac
    return False


def _names(root: Path, *options: str) -> set[str]:
    return {os.fsdecode(name) for name in _git(root, "ls-files", "-z", *options).split(b"\0") if name}


def _git(folder: Path, *arguments: str) -> bytes:
    # A project's own settings can name a program to run (fsmonitor), and GIT_DIR could point elsewhere
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    command = ["git", "-c", "core.fsmonitor=false", *arguments]
    return subprocess.run(
        command, cwd=folder, env=environment, stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=30
    ).stdout
