"""
Which project files may be shown to an outside reviewer.

Two rules apply to every file, whether the caller listed it or the reviewer asked for it: files
with names used for secrets are refused, and so are files that contain a recognizable key.
"""

import re
from fnmatch import fnmatch
from pathlib import PurePath

_SECRET_FOLDERS = {".ssh", ".aws", ".gnupg"}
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
    | \bsk-(?=[\w-]*[0-9])(?=[\w-]*[A-Z])(?=[\w-]*[a-z])[\w-]{32,}               # OpenAI, Anthropic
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
    return _SECRET_TEXT.search(text) is not None
