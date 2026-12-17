"""Which files a reviewer may open (FR-030, SC-012)."""

import os
import subprocess

import pytest

from tools.project_lookup.access import ProjectAccess, Unreadable, read_bytes


def git(folder, *arguments):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *arguments], cwd=folder, check=True)


@pytest.fixture
def project(tmp_path):
    """A git project with ordinary, ignored and secret files, and a file beside it."""
    root = tmp_path / "project"
    (root / "src").mkdir(parents=True)
    (root / "specs").mkdir()
    git(root, "init", "-q")
    for name, text in {
        "src/app.py": "def run():\n    return helper()\n",
        "src/helper.py": "def helper():\n    return 42\n",
        "specs/spec.md": "# Spec\n",
        ".gitignore": "ignored.txt\ntracked-but-ignored.txt\n.env\nlogs/\n",
        ".env": "A=1\n",
        ".env.example": "A=\n",
        "ignored.txt": "PRIVATE\n",
        "tracked-but-ignored.txt": "PRIVATE\n",
        "server.pem": "PRIVATE\n",
        "notes.md": "token: AK" + "IA" + "ABCDEFGH23456789\n",
        "ünïcode name.md": "fine\n",
    }.items():
        (root / name).write_text(text)
    (root / "image.png").write_bytes(b"\x89PNG\x00\x00")
    (tmp_path / "outside.txt").write_text("PRIVATE\n")
    (root / "link-out.txt").symlink_to(tmp_path / "outside.txt")
    (root / "link-env.txt").symlink_to(root / ".env")
    (root / "link-in.py").symlink_to(root / "src" / "app.py")
    git(root, "add", "src", "specs", ".gitignore", "server.pem", "link-out.txt", "link-env.txt", "link-in.py")
    git(root, "add", "-f", "tracked-but-ignored.txt")
    git(root, "commit", "-qm", "x")
    (root / "new.py").write_text("print('new')\n")  # Not added to git yet
    return root


@pytest.fixture
def access(project):
    return ProjectAccess.for_document(str(project / "specs" / "spec.md"))


@pytest.mark.parametrize(
    "path", ["src/app.py", "new.py", ".env.example", "./src/app.py", "link-in.py", "ünïcode name.md"]
)
def test_allowed(access, path):
    assert access.read(path)


def test_an_absolute_path_inside_the_project_is_allowed(access, project):
    assert access.read(str(project / "src" / "app.py")) == "def run():\n    return helper()\n"


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        "ignored.txt",
        "tracked-but-ignored.txt",
        "server.pem",
        "notes.md",
        "image.png",
        "../outside.txt",
        "src/../../outside.txt",
        "link-out.txt",
        "link-env.txt",
        ".git/config",
        ".git/HEAD",
        "/etc/passwd",
        "~/.ssh/config",
        "src",
        "",
        "missing.py",
        "src/app.py\x00.txt",
    ],
)
def test_refused(access, path):
    assert access.read(path) is None


def test_an_absolute_path_outside_is_refused(access, project):
    assert access.read(str(project.parent / "outside.txt")) is None


def test_refused_files_are_not_listed(access):
    listed = set(access.files())
    assert {"src/app.py", "src/helper.py", "new.py", ".env.example"} <= listed
    assert not listed & {".env", "ignored.txt", "tracked-but-ignored.txt", "server.pem", "link-out.txt", "link-env.txt"}


def test_a_file_swapped_for_a_link_during_the_review_is_refused(access, project):
    target = project / "src" / "helper.py"
    target.unlink()
    target.symlink_to(project.parent / "outside.txt")
    assert access.read("src/helper.py") is None


def test_a_folder_swapped_for_a_link_during_the_review_is_refused(access, project):
    (project.parent / "evil").mkdir()
    (project.parent / "evil" / "app.py").write_text("PRIVATE")
    (project / "src").rename(project / "old")
    (project / "src").symlink_to(project.parent / "evil")
    assert access.read("src/app.py") is None


def test_files_added_after_the_review_started_are_refused(access, project):
    (project / "late.py").write_text("x = 1\n")
    assert access.read("late.py") is None


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_a_file_swapped_for_a_pipe_does_not_hang(access, project):
    (project / "src" / "helper.py").unlink()
    os.mkfifo(project / "src" / "helper.py")
    assert access.read("src/helper.py") is None


def test_no_access_when_the_project_is_the_home_folder(project, monkeypatch):
    monkeypatch.setenv("HOME", str(project))
    assert ProjectAccess.for_document(str(project / "specs" / "spec.md")) is None


def test_the_innermost_project_counts(project):
    inner = project / "vendor" / "inner"
    inner.mkdir(parents=True)
    (inner / "spec.md").write_text("# Spec\n")
    git(inner, "init", "-q")
    access = ProjectAccess.for_document(str(inner / "spec.md"))
    assert list(access.files()) == ["spec.md"]
    assert access.read("../../src/app.py") is None


def test_a_project_that_points_elsewhere_gives_no_access(project):
    """A project's settings can name any folder as its files."""
    (project.parent / "elsewhere").mkdir()
    git(project, "config", "core.worktree", str(project.parent / "elsewhere"))
    assert ProjectAccess.for_document(str(project / "specs" / "spec.md")) is None


def test_reading_a_folder_leaves_nothing_open(project):
    before = len(os.listdir("/dev/fd")) if os.path.isdir("/dev/fd") else 0
    for _ in range(20):
        with pytest.raises(Unreadable):
            read_bytes(project / "src")
    assert before == 0 or len(os.listdir("/dev/fd")) <= before + 1


def test_no_access_without_git(tmp_path):
    (tmp_path / "spec.md").write_text("# Spec\n")
    assert ProjectAccess.for_document(str(tmp_path / "spec.md")) is None


@pytest.mark.parametrize("through_folder", [False, True])
def test_a_link_into_another_project_opens_neither(project, tmp_path, through_folder):
    """Whoever named the link meant to show one file, not the project behind it."""
    other = tmp_path / "private"
    (other / "docs").mkdir(parents=True)
    (other / "docs" / "spec.md").write_text("# Spec\n")
    git(other, "init", "-q")
    if through_folder:
        (project / "linked").symlink_to(other / "docs")
        path = project / "linked" / "spec.md"
    else:
        path = project / "spec-link.md"
        path.symlink_to(other / "docs" / "spec.md")

    assert ProjectAccess.for_document(str(path)) is None
    assert ProjectAccess.for_files([str(path)]) is None
    assert ProjectAccess.for_files([str(project / "src"), str(path)]) is None
    assert ProjectAccess.for_document(str(other / "docs" / "spec.md")) is not None
