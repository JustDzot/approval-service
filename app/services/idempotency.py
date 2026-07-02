import hashlib
import json

from sqlalchemy.orm import Session

from app.models import IdempotencyRecord


def hash_body(body: dict) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class IdempotencyConflict(Exception):
    """Raised when the same idempotency key is reused with a different body."""


def get_cached_response(
    db: Session, *, workspace_id: str, endpoint: str, idempotency_key: str, request_body: dict
) -> tuple[int, dict] | None:
    """Return the cached (status_code, body) for a previously seen key.

    Raises IdempotencyConflict if the key was already used with a different
    request body. Returns None if this is a brand-new key.
    """
    record = (
        db.query(IdempotencyRecord)
        .filter_by(workspace_id=workspace_id, endpoint=endpoint, idempotency_key=idempotency_key)
        .one_or_none()
    )
    if record is None:
        return None

    if record.request_hash != hash_body(request_body):
        raise IdempotencyConflict(
            "Idempotency-Key was already used with a different request body"
        )

    return record.response_status, record.response_body


def store_response(
    db: Session,
    *,
    workspace_id: str,
    endpoint: str,
    idempotency_key: str,
    request_body: dict,
    response_status: int,
    response_body: dict,
) -> None:
    record = IdempotencyRecord(
        workspace_id=workspace_id,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        request_hash=hash_body(request_body),
        response_status=response_status,
        response_body=response_body,
    )
    db.add(record)
    db.flush()
