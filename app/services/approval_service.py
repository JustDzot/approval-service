import logging

from sqlalchemy.orm import Session

from app.models import (
    FINAL_STATUSES,
    ApprovalRequest,
    ApprovalStatus,
    AuditAction,
    AuditLogEntry,
    OutboxEvent,
    SourceType,
    _utcnow,
)

logger = logging.getLogger("approval_service.audit")


class NotFoundError(Exception):
    pass


class AlreadyFinalizedError(Exception):
    def __init__(self, current_status: str):
        self.current_status = current_status
        super().__init__(f"Approval request is already finalized with status={current_status}")


def create_request(
    db: Session,
    *,
    workspace_id: str,
    actor_user_id: str,
    source_type: str,
    source_id: str,
    title: str,
    description: str | None,
    reviewer_user_ids: list[str],
) -> ApprovalRequest:
    req = ApprovalRequest(
        workspace_id=workspace_id,
        source_type=SourceType(source_type),
        source_id=source_id,
        title=title,
        description=description,
        reviewer_user_ids=reviewer_user_ids,
        status=ApprovalStatus.pending,
        created_by=actor_user_id,
    )
    db.add(req)
    db.flush()  # assign id

    _record_audit(
        db,
        request=req,
        actor_user_id=actor_user_id,
        action=AuditAction.created,
        from_status=None,
        to_status=ApprovalStatus.pending.value,
        details={"sourceType": source_type, "sourceId": source_id},
    )
    _record_event(
        db,
        request=req,
        event_type="approval_request.created",
        extra={"sourceType": source_type, "sourceId": source_id},
    )

    logger.info(
        "approval_request_created",
        extra={"workspace_id": workspace_id, "request_id": req.id, "actor_user_id": actor_user_id},
    )
    return req


def get_request(db: Session, *, workspace_id: str, request_id: str) -> ApprovalRequest:
    req = (
        db.query(ApprovalRequest)
        .filter_by(id=request_id, workspace_id=workspace_id)
        .one_or_none()
    )
    if req is None:
        raise NotFoundError(f"Approval request {request_id} not found in workspace {workspace_id}")
    return req


def list_requests(
    db: Session,
    *,
    workspace_id: str,
    status: str | None,
    source_type: str | None,
    limit: int,
    offset: int,
) -> tuple[list[ApprovalRequest], int]:
    query = db.query(ApprovalRequest).filter_by(workspace_id=workspace_id)
    if status:
        query = query.filter_by(status=ApprovalStatus(status))
    if source_type:
        query = query.filter_by(source_type=SourceType(source_type))

    total = query.count()
    items = (
        query.order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return items, total


def _apply_decision(
    db: Session,
    *,
    workspace_id: str,
    request_id: str,
    actor_user_id: str,
    new_status: ApprovalStatus,
    action: AuditAction,
    note: str | None,
    note_field: str,
) -> ApprovalRequest:
    req = get_request(db, workspace_id=workspace_id, request_id=request_id)

    if req.status in FINAL_STATUSES:
        raise AlreadyFinalizedError(current_status=req.status.value)

    from_status = req.status.value
    req.status = new_status
    req.decided_by = actor_user_id
    req.decision_note = note
    req.decided_at = _utcnow()
    db.flush()

    _record_audit(
        db,
        request=req,
        actor_user_id=actor_user_id,
        action=action,
        from_status=from_status,
        to_status=new_status.value,
        details={note_field: note} if note is not None else {},
    )
    _record_event(
        db,
        request=req,
        event_type=f"approval_request.{new_status.value}",
        extra={note_field: note} if note is not None else {},
    )

    logger.info(
        "approval_request_decided",
        extra={
            "workspace_id": workspace_id,
            "request_id": req.id,
            "actor_user_id": actor_user_id,
            "from_status": from_status,
            "to_status": new_status.value,
        },
    )
    return req


def approve_request(db: Session, *, workspace_id: str, request_id: str, actor_user_id: str, comment: str | None):
    return _apply_decision(
        db,
        workspace_id=workspace_id,
        request_id=request_id,
        actor_user_id=actor_user_id,
        new_status=ApprovalStatus.approved,
        action=AuditAction.approved,
        note=comment,
        note_field="comment",
    )


def reject_request(db: Session, *, workspace_id: str, request_id: str, actor_user_id: str, reason: str):
    return _apply_decision(
        db,
        workspace_id=workspace_id,
        request_id=request_id,
        actor_user_id=actor_user_id,
        new_status=ApprovalStatus.rejected,
        action=AuditAction.rejected,
        note=reason,
        note_field="reason",
    )


def cancel_request(db: Session, *, workspace_id: str, request_id: str, actor_user_id: str, reason: str):
    return _apply_decision(
        db,
        workspace_id=workspace_id,
        request_id=request_id,
        actor_user_id=actor_user_id,
        new_status=ApprovalStatus.cancelled,
        action=AuditAction.cancelled,
        note=reason,
        note_field="reason",
    )


def _record_audit(
    db: Session,
    *,
    request: ApprovalRequest,
    actor_user_id: str,
    action: AuditAction,
    from_status: str | None,
    to_status: str,
    details: dict,
) -> AuditLogEntry:
    entry = AuditLogEntry(
        workspace_id=request.workspace_id,
        request_id=request.id,
        actor_user_id=actor_user_id,
        action=action,
        from_status=from_status,
        to_status=to_status,
        details=details,
    )
    db.add(entry)
    db.flush()
    return entry


def _record_event(db: Session, *, request: ApprovalRequest, event_type: str, extra: dict) -> OutboxEvent:
    payload = {
        "requestId": request.id,
        "workspaceId": request.workspace_id,
        "sourceType": request.source_type.value,
        "sourceId": request.source_id,
        "status": request.status.value,
        **extra,
    }
    event = OutboxEvent(
        workspace_id=request.workspace_id,
        request_id=request.id,
        event_type=event_type,
        payload=payload,
    )
    db.add(event)
    db.flush()
    return event
