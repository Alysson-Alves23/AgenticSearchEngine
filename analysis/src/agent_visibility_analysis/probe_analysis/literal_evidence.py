from __future__ import annotations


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
