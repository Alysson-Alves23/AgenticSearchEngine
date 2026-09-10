from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


class InvalidCursorError(ValueError):
    """Raised when an opaque keyset cursor cannot be safely decoded."""


@dataclass(frozen=True)
class SnapshotCursor:
    created_at: datetime
    snapshot_id: UUID


@dataclass(frozen=True)
class RunCursor:
    snapshot_id: UUID
    created_at: datetime
    run_id: UUID
    filter_sha256: str


@dataclass(frozen=True)
class EvidenceCursor:
    snapshot_id: UUID
    created_at: datetime
    run_id: UUID
    item_key: str
    filter_sha256: str


def encode_snapshot_cursor(cursor: SnapshotCursor) -> str:
    payload = json.dumps(
        {
            "created_at": cursor.created_at.isoformat(),
            "snapshot_id": str(cursor.snapshot_id),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode()


def decode_snapshot_cursor(value: str) -> SnapshotCursor:
    payload = _decode_cursor(value, {"created_at", "snapshot_id"})
    try:
        created_at = datetime.fromisoformat(payload["created_at"])
        if created_at.tzinfo is None:
            raise ValueError("cursor timestamp must include a timezone")
        snapshot_id = UUID(payload["snapshot_id"])
    except (TypeError, ValueError) as exc:
        raise InvalidCursorError("The pagination cursor is invalid") from exc
    return SnapshotCursor(created_at=created_at, snapshot_id=snapshot_id)


def encode_run_cursor(cursor: RunCursor) -> str:
    payload = json.dumps(
        {
            "snapshot_id": str(cursor.snapshot_id),
            "created_at": cursor.created_at.isoformat(),
            "run_id": str(cursor.run_id),
            "filter_sha256": cursor.filter_sha256,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode()


def decode_run_cursor(value: str) -> RunCursor:
    payload = _decode_cursor(
        value,
        {"snapshot_id", "created_at", "run_id", "filter_sha256"},
    )
    try:
        snapshot_id = UUID(payload["snapshot_id"])
        created_at = datetime.fromisoformat(payload["created_at"])
        if created_at.tzinfo is None:
            raise ValueError("cursor timestamp must include a timezone")
        run_id = UUID(payload["run_id"])
        filter_sha256 = payload["filter_sha256"]
        if len(filter_sha256) != 64:
            raise ValueError("cursor filter identity is invalid")
        bytes.fromhex(filter_sha256)
    except (TypeError, ValueError) as exc:
        raise InvalidCursorError("The pagination cursor is invalid") from exc
    return RunCursor(
        snapshot_id=snapshot_id,
        created_at=created_at,
        run_id=run_id,
        filter_sha256=filter_sha256,
    )


def encode_evidence_cursor(cursor: EvidenceCursor) -> str:
    payload = json.dumps(
        {
            "snapshot_id": str(cursor.snapshot_id),
            "created_at": cursor.created_at.isoformat(),
            "run_id": str(cursor.run_id),
            "item_key": cursor.item_key,
            "filter_sha256": cursor.filter_sha256,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode()


def decode_evidence_cursor(value: str) -> EvidenceCursor:
    payload = _decode_cursor(
        value,
        {
            "snapshot_id",
            "created_at",
            "run_id",
            "item_key",
            "filter_sha256",
        },
    )
    try:
        created_at = datetime.fromisoformat(payload["created_at"])
        if created_at.tzinfo is None:
            raise ValueError("cursor timestamp must include a timezone")
        snapshot_id = UUID(payload["snapshot_id"])
        run_id = UUID(payload["run_id"])
        item_key = payload["item_key"]
        filter_sha256 = payload["filter_sha256"]
        if not item_key or len(filter_sha256) != 64:
            raise ValueError("cursor identity is invalid")
        bytes.fromhex(filter_sha256)
    except (TypeError, ValueError) as exc:
        raise InvalidCursorError("The pagination cursor is invalid") from exc
    return EvidenceCursor(
        snapshot_id=snapshot_id,
        created_at=created_at,
        run_id=run_id,
        item_key=item_key,
        filter_sha256=filter_sha256,
    )


def _decode_cursor(value: str, expected_fields: set[str]) -> dict[str, str]:
    try:
        padding = "=" * (-len(value) % 4)
        payload = json.loads(
            base64.b64decode(
                value + padding,
                altchars=b"-_",
                validate=True,
            )
        )
        if not isinstance(payload, dict):
            raise TypeError("cursor payload is not an object")
        if set(payload) != expected_fields:
            raise ValueError("cursor payload fields are invalid")
        if not all(isinstance(item, str) for item in payload.values()):
            raise TypeError("cursor payload values must be strings")
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidCursorError("The pagination cursor is invalid") from exc
    return payload
