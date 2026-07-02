import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SourceType(str, enum.Enum):
    publication = "publication"
    scenario = "scenario"
    edit = "edit"
    external = "external"


class ApprovalStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


FINAL_STATUSES = {ApprovalStatus.approved, ApprovalStatus.rejected, ApprovalStatus.cancelled}


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _uuid("areq"))
    workspace_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)

    source_type: Mapped[SourceType] = mapped_column(Enum(SourceType, native_enum=False, length=32), nullable=False)
    source_id: Mapped[str] = mapped_column(String(128), nullable=False)

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # External user ids, stored as a JSON array of strings.
    reviewer_user_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    status: Mapped[ApprovalStatus] = mapped_column(
        Enum(ApprovalStatus, native_enum=False, length=32), nullable=False, default=ApprovalStatus.pending
    )

    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    decided_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Free-text note attached to the final decision: "comment" for approve,
    # "reason" for reject/cancel. Kept as one column since only one is ever set.
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    audit_entries: Mapped[list["AuditLogEntry"]] = relationship(
        back_populates="request", cascade="all, delete-orphan", order_by="AuditLogEntry.created_at"
    )

    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_approval_requests_id_workspace"),
    )


class AuditAction(str, enum.Enum):
    created = "created"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


class AuditLogEntry(Base):
    """Immutable trail of who changed what on an approval request."""

    __tablename__ = "audit_log_entries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _uuid("audit"))
    workspace_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    request_id: Mapped[str] = mapped_column(String(64), ForeignKey("approval_requests.id"), index=True, nullable=False)

    actor_user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[AuditAction] = mapped_column(Enum(AuditAction, native_enum=False, length=32), nullable=False)

    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)

    # Sanitized, structured detail about the change (e.g. {"comment": "..."}).
    # Never store secrets/tokens/emails/URLs here -- only ids and free text
    # the client explicitly provided for this action (comment/reason).
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    request: Mapped["ApprovalRequest"] = relationship(back_populates="audit_entries")


class OutboxEvent(Base):
    """Append-only event log, ready for a future publisher (outbox pattern).

    A separate worker/process can poll `published_at IS NULL`, publish to a
    broker, and mark rows as published, without any change to this service.
    """

    __tablename__ = "outbox_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _uuid("evt"))
    workspace_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    request_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IdempotencyRecord(Base):
    """Stores the outcome of a previous request so retries are safe.

    Scoped by (workspace_id, endpoint, idempotency_key). If the same key is
    replayed with a different request body, that is treated as a client
    error (409) rather than silently returning a stale response.
    """

    __tablename__ = "idempotency_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _uuid("idem"))
    workspace_id: Mapped[str] = mapped_column(String(128), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)

    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict] = mapped_column(JSON, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("workspace_id", "endpoint", "idempotency_key", name="uq_idempotency_scope"),
    )
