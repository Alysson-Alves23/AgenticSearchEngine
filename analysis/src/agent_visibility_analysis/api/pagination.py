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
        if set(payload) != {"created_at", "snapshot_id"}:
            raise ValueError("cursor payload fields are invalid")
        created_at = datetime.fromisoformat(payload["created_at"])
        if created_at.tzinfo is None:
            raise ValueError("cursor timestamp must include a timezone")
        snapshot_id = UUID(payload["snapshot_id"])
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidCursorError("The pagination cursor is invalid") from exc
    return SnapshotCursor(created_at=created_at, snapshot_id=snapshot_id)
