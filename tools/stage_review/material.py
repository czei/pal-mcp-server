"""Loads the document under review and its reference material."""

import hashlib
import re
from itertools import count
from pathlib import Path
from typing import Optional

from tools.project_lookup.access import Unreadable, decode, is_secret_name, read_bytes
from tools.stage_review.models import (
    MaterialFile,
    NotReviewable,
    ReviewMaterial,
    StageDefinition,
    StageReviewRequest,
)
from utils.file_utils import _add_line_numbers, resolve_and_validate_path
from utils.token_utils import estimate_tokens

# Share of the context window the documents may fill. The rest is for instructions and the answer.
MATERIAL_SHARE = 0.75

# Both are still there in an untouched template. A written document may have forgotten one of them,
# which is for the reviewer to report.
_UNFILLED_TITLE = re.compile(r"(?m)^#\s.*\[FEATURE(?: NAME)?\]")
_UNFILLED_DETAILS = re.compile(r"\[###-feature-name\]|\$ARGUMENTS")


def check_paths(request: StageReviewRequest) -> None:
    """Report unusable paths without opening anything.

    Raises:
        ValueError: A path is relative, forbidden or a folder.
    """
    for path in (request.primary_document, *request.references):
        _validate(path)


def load_material(request: StageReviewRequest, stage: StageDefinition, context_window: int) -> ReviewMaterial:
    """Read everything the reviewer will see.

    Raises:
        NotReviewable: The document under review cannot be reviewed.
        ValueError: A path is relative, forbidden or a folder.
    """
    primary_path = _validate(request.primary_document)
    reference_paths: dict[Path, str] = {}  # Real path to the path the caller gave
    for reference in request.references:
        path = _validate(reference)
        if path != primary_path:
            reference_paths.setdefault(path, reference)

    top = _project_folder(primary_path)
    budget = int(context_window * MATERIAL_SHARE)

    try:
        primary = _read(primary_path, request.primary_document, top)
    except Unreadable as reason:
        raise NotReviewable(f"The document {reason}.") from None
    if not primary.raw_text.strip():
        raise NotReviewable("The document is empty.")
    if _UNFILLED_TITLE.search(primary.raw_text) and _UNFILLED_DETAILS.search(primary.raw_text):
        raise NotReviewable("The document is still an unfilled template.")
    if primary.tokens > budget:
        raise NotReviewable("The document is too large for the reviewer.")

    material = ReviewMaterial(primary=primary)

    # The stage's usual references first, so that they are the last to be left out
    expected_names = [name for expected in stage.expected_references for name in expected.file_names]
    for path, given in sorted(reference_paths.items(), key=lambda item: item[0].name not in expected_names):
        try:
            reference = _read(path, given, top)
        except Unreadable as reason:
            material.omitted.append((str(path), str(reason)))
            continue
        taken = {material.primary.name, *(r.name for r in material.references)}
        if reference.name in taken:  # Two files outside the project can share a name
            copies = (f"{reference.name} ({number})" for number in count(2))
            reference.name = next(name for name in copies if name not in taken)
        if material.tokens + reference.tokens > budget:
            material.omitted.append((str(path), "did not fit in the reviewer's context window"))
        else:
            material.references.append(reference)

    supplied = {p.name for p in reference_paths}
    material.missing = [
        expected
        for expected in stage.expected_references
        if not supplied.intersection(expected.file_names) and not _holds(primary.raw_text, expected.in_document)
    ]
    return material


def _validate(path: str) -> Path:
    try:
        resolved = resolve_and_validate_path(path)
    except PermissionError as error:
        raise ValueError(str(error)) from None
    if resolved.is_dir():
        raise ValueError(f"List individual files, not folders: {path}")
    return resolved


def _project_folder(document: Path) -> Path:
    """The folder that names shown to the reviewer start from. Nothing above it is revealed."""
    for folder in document.parents:
        if (folder / ".git").exists() or (folder / ".specify").exists():
            return folder
    return document.parent


def _read(path: Path, given: str, top: Path) -> MaterialFile:
    """Read a file once. What is hashed, checked and shown all comes from that one copy."""
    if is_secret_name(path) or is_secret_name(given):  # They differ when the path is a link
        raise Unreadable("has a name used for secrets, so it was not opened")
    original = read_bytes(path)
    text = decode(original)
    numbered = _add_line_numbers(text)
    name = path.relative_to(top).as_posix() if path.is_relative_to(top) else path.name
    return MaterialFile(
        str(path), name, numbered, text, estimate_tokens(numbered), hashlib.sha256(original).hexdigest()
    )


def _holds(text: str, pattern: Optional[str]) -> bool:
    return pattern is not None and re.search(pattern, text) is not None
