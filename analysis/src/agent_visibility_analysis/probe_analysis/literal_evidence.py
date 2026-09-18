from __future__ import annotations

import re


class LiteralEvidenceError(ValueError):
    """Evidence cannot be anchored uniquely in the original response."""


def locate_unique_literal(response_text: str, evidence_text: str) -> tuple[int, int]:
    """Return a unique Python string span for literal evidence text."""

    if not evidence_text.strip():
        raise LiteralEvidenceError("evidence text is empty")

    start = response_text.find(evidence_text)
    if start < 0:
        raise LiteralEvidenceError("evidence text is not literal response text")

    if response_text.find(evidence_text, start + 1) >= 0:
        raise LiteralEvidenceError("evidence text is ambiguous")

    return start, start + len(evidence_text)


def locate_unique_model_evidence(
    response_text: str,
    evidence_text: str,
) -> tuple[int, int]:
    """Locate model evidence while tolerating whitespace reflow.

    Providers may replace a response newline with a space while copying an
    evidence phrase. The returned span always uses the original response text,
    so persisted evidence remains an exact, auditable substring.
    """

    try:
        return locate_unique_literal(response_text, evidence_text)
    except LiteralEvidenceError as exc:
        literal_error = exc
        if not evidence_text.strip():
            raise

    parts = [part for part in re.split(r"\s+", evidence_text.strip()) if part]
    if not parts:
        raise literal_error
    markdown_marker = r"(?:(?:\*\*|__|~~|\*|_)*)"

    def tolerant_token(token: str) -> str:
        pieces = re.split(r"(\W+)", token)
        return "".join(
            (
                f"{markdown_marker}{re.escape(piece)}{markdown_marker}"
                if piece and re.match(r"\w", piece)
                else re.escape(piece)
            )
            for piece in pieces
        )

    pattern = r"\s+".join(
        tolerant_token(part)
        for part in parts
    )
    matches = list(re.finditer(pattern, response_text))
    if not matches:
        raise literal_error
    if len(matches) > 1:
        raise LiteralEvidenceError("evidence text is ambiguous")
    match = matches[0]
    return match.start(), match.end()
