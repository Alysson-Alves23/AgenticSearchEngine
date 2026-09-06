from __future__ import annotations

from uuid import UUID


class InvalidJudgeContract(ValueError):
    """A shared structural or literal-evidence validation failure."""


def validate_exact_entity_ids(
    returned_ids: list[UUID],
    expected_ids: set[UUID],
    *,
    entity_label: str,
) -> None:
    actual_ids = set(returned_ids)
    if len(returned_ids) != len(actual_ids):
        raise InvalidJudgeContract(
            f"Judge returned duplicate {entity_label}"
        )

    unknown_ids = actual_ids - expected_ids
    missing_ids = expected_ids - actual_ids
    if unknown_ids or missing_ids:
        raise InvalidJudgeContract(
            f"Judge {entity_label} must contain exactly the supplied entity ids"
        )


def validate_literal_span(
    *,
    start: int,
    end: int,
    text: str,
    response_text: str,
    evidence_label: str,
) -> None:
    if end <= start:
        raise InvalidJudgeContract(
            f"{evidence_label} span must be non-empty"
        )
    if end > len(response_text):
        raise InvalidJudgeContract(
            f"{evidence_label} span exceeds response text"
        )
    if response_text[start:end] != text:
        raise InvalidJudgeContract(
            f"{evidence_label} text does not match its span"
        )
