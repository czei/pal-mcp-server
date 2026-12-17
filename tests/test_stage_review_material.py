"""What the reviewer is given to read."""

import hashlib
import os
from pathlib import Path

import pytest

from tests.stage_review_helpers import SPEC
from tools.stage_review.material import load_material
from tools.stage_review.models import NotReviewable, StageReviewRequest
from tools.stage_review.stages import STAGES


def _load(document, *references, window=1_000_000):
    request = StageReviewRequest(stage="spec", primary_document=str(document), references=[str(r) for r in references])
    return load_material(request, STAGES["spec"], window)


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "spec.md").write_text(SPEC)
    (tmp_path / "constitution.md").write_text("# Constitution\n\nBe kind.\n")
    return tmp_path


def test_line_numbers_and_hash_come_from_the_same_bytes(folder):
    original = SPEC.replace("\n", "\r\n").encode()
    (folder / "spec.md").write_bytes(original)

    material = _load(folder / "spec.md")

    assert material.sha256 == hashlib.sha256(original).hexdigest()
    assert "   1│ # Feature Specification: Parcel Tracking\n   2│ \n" in material.primary.text
    assert "\r" not in material.primary.text


def test_references_are_whole_or_left_out(folder):
    (folder / "big.md").write_text("word " * 20_000)
    (folder / "small.md").write_text("small note")

    material = _load(
        folder / "spec.md", folder / "big.md", folder / "small.md", folder / "constitution.md", window=10_000
    )

    assert [r.path for r in material.references] == [str(folder / "constitution.md"), str(folder / "small.md")]
    assert [path for path, _ in material.omitted] == [str(folder / "big.md")]
    assert "did not fit" in material.omitted[0][1]


def test_missing_references_are_named_with_what_they_affect(folder):
    material = _load(folder / "spec.md")
    assert [m.name for m in material.missing] == ["constitution"]  # The Input line holds the request
    assert material.missing[0].checks

    (folder / "spec.md").write_text("# Feature Specification: Parcels\n\nSome text\n")
    assert [m.name for m in _load(folder / "spec.md").missing] == ["original feature request", "constitution"]


def test_secrets_and_unreadable_files_are_left_out_with_a_reason(folder):
    (folder / ".env").write_text("A=1")
    (folder / "notes.md").write_text("key: AK" + "IA" + "ABCDEFGH23456789")
    (folder / "image.md").write_bytes(b"\x89PNG\x00\x00")

    material = _load(folder / "spec.md", folder / ".env", folder / "notes.md", folder / "image.md", folder / "gone.md")

    assert material.references == []
    reasons = {path.rsplit("/", 1)[1]: reason for path, reason in material.omitted}
    assert "secret" in reasons[".env"] and "secret" in reasons["notes.md"]
    assert "text" in reasons["image.md"] and "not found" in reasons["gone.md"]


def test_the_document_itself_is_not_repeated_as_a_reference(folder):
    (folder / "link.md").symlink_to(folder / "spec.md")
    assert _load(folder / "spec.md", folder / "spec.md", folder / "link.md").references == []


@pytest.mark.parametrize(
    "text, reason",
    [
        ("", "empty"),
        ("  \n\n", "empty"),
        ("# Feature Specification: [FEATURE NAME]\n\n**Input**: $ARGUMENTS\n", "template"),
        ("# Feature Specification: Keys\n\nAK" + "IA" + "ABCDEFGH23456789\n", "secret"),
        ("# Feature Specification: Long\n" + "word " * 50_000, "too large"),
    ],
)
def test_documents_that_cannot_be_reviewed(folder, text, reason):
    (folder / "spec.md").write_text(text)
    with pytest.raises(NotReviewable, match=reason):
        _load(folder / "spec.md", window=10_000)


def test_a_written_document_with_a_forgotten_title_is_reviewed(folder):
    (folder / "spec.md").write_text(SPEC.replace("Parcel Tracking", "[FEATURE NAME]"))
    assert _load(folder / "spec.md").primary


@pytest.mark.parametrize("name", ["spec", "plan", "tasks"])
def test_the_real_templates_count_as_unfilled(folder, name):
    template = Path(__file__).parent.parent / ".specify" / "templates" / f"{name}-template.md"
    (folder / "spec.md").write_text(template.read_text())
    with pytest.raises(NotReviewable, match="template"):
        _load(folder / "spec.md")


def test_a_missing_document_cannot_be_reviewed(folder):
    with pytest.raises(NotReviewable, match="not found"):
        _load(folder / "nothing.md")


def test_folders_and_relative_paths_are_errors(folder):
    (folder / "docs").mkdir()
    with pytest.raises(ValueError, match="docs"):
        _load(folder / "spec.md", folder / "docs")
    with pytest.raises(ValueError, match="docs"):
        _load(folder / "docs")
    with pytest.raises(ValueError, match="absolute"):
        _load("spec.md")


def test_a_link_with_a_secret_name_is_refused_whatever_it_points_to(folder):
    (folder / "plain.txt").write_text("password: hunter2")
    (folder / ".env").symlink_to(folder / "plain.txt")
    material = _load(folder / "spec.md", folder / ".env")
    assert material.references == [] and "secret" in material.omitted[0][1]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_a_named_pipe_does_not_hang(folder):
    os.mkfifo(folder / "pipe.md")
    material = _load(folder / "spec.md", folder / "pipe.md")
    assert "not a regular file" in material.omitted[0][1]


def test_names_never_show_folders_above_the_project(tmp_path):
    project, elsewhere = tmp_path / "project", tmp_path / "elsewhere"
    (project / "specs" / "1").mkdir(parents=True)
    (project / ".git").mkdir()
    elsewhere.mkdir()
    (project / "specs" / "1" / "spec.md").write_text(SPEC)
    (project / "notes.md").write_text("inside")
    (elsewhere / "other.md").write_text("outside")

    material = _load(project / "specs" / "1" / "spec.md", project / "notes.md", elsewhere / "other.md")

    assert material.primary.name == "specs/1/spec.md"
    assert [r.name for r in material.references] == ["notes.md", "other.md"]


def test_the_original_request_can_be_a_file(folder):
    (folder / "spec.md").write_text("# Feature Specification: Parcels\n\n**Input**:\n\n## Requirements\n")
    assert "original feature request" in [m.name for m in _load(folder / "spec.md").missing]
    (folder / "feature-request.md").write_text("Let customers follow parcels")
    missing = _load(folder / "spec.md", folder / "feature-request.md").missing
    assert "original feature request" not in [m.name for m in missing]


def test_references_with_the_same_name_stay_apart(folder, tmp_path_factory):
    others = [tmp_path_factory.mktemp("a") / "notes.md", tmp_path_factory.mktemp("b") / "notes.md"]
    for path in others:
        path.write_text(str(path))
    names = [r.name for r in _load(folder / "spec.md", *others).references]
    assert names == ["notes.md", "notes.md (2)"]
