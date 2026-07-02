import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import Principal, get_principal, require_action
from app.config import get_settings
from app.database import get_db
from app.schemas import (
    ApprovalRequestCreate,
    ApprovalRequestListOut,
    ApprovalRequestOut,
    ApproveDecision,
    CancelDecision,
    RejectDecision,
)
from app.services import approval_service
from app.services.idempotency import IdempotencyConflict, get_cached_response, store_response

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/approval-requests", tags=["approval-requests"])
logger = logging.getLogger("approval_service.api")
settings = get_settings()


def _idempotency_lookup(
    db: Session, *, workspace_id: str, endpoint: str, idempotency_key: str | None, body: dict
) -> tuple[int, dict] | None:
    if not idempotency_key:
        return None
    try:
        return get_cached_response(
            db, workspace_id=workspace_id, endpoint=endpoint, idempotency_key=idempotency_key, request_body=body
        )
    except IdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _idempotency_store(
    db: Session,
    *,
    workspace_id: str,
    endpoint: str,
    idempotency_key: str | None,
    request_body: dict,
    response_status: int,
    response_body: dict,
) -> None:
    if not idempotency_key:
        return
    store_response(
        db,
        workspace_id=workspace_id,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        request_body=request_body,
        response_status=response_status,
        response_body=response_body,
    )


@router.post("", status_code=201, response_model=None)
def create_approval_request(
    body: ApprovalRequestCreate,
    workspace_id: str = Path(...),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    require_action(principal, "approval:create")

    endpoint = "POST /approval-requests"
    request_body = body.model_dump()

    cached = _idempotency_lookup(
        db, workspace_id=workspace_id, endpoint=endpoint, idempotency_key=idempotency_key, body=request_body
    )
    if cached is not None:
        status_code, cached_body = cached
        return JSONResponse(status_code=status_code, content=cached_body)

    try:
        req = approval_service.create_request(
            db,
            workspace_id=workspace_id,
            actor_user_id=principal.user_id,
            source_type=body.sourceType,
            source_id=body.sourceId,
            title=body.title,
            description=body.description,
            reviewer_user_ids=body.reviewerUserIds,
        )
        response_body = jsonable_encoder(ApprovalRequestOut.from_model(req))
        _idempotency_store(
            db,
            workspace_id=workspace_id,
            endpoint=endpoint,
            idempotency_key=idempotency_key,
            request_body=request_body,
            response_status=201,
            response_body=response_body,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return JSONResponse(status_code=201, content=response_body)


@router.get("", response_model=ApprovalRequestListOut)
def list_approval_requests(
    workspace_id: str = Path(...),
    status: str | None = Query(default=None, pattern="^(pending|approved|rejected|cancelled)$"),
    source_type: str | None = Query(
        default=None, alias="sourceType", pattern="^(publication|scenario|edit|external)$"
    ),
    limit: int = Query(default=settings.default_page_size, ge=1, le=settings.max_page_size),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    require_action(principal, "approval:read")

    items, total = approval_service.list_requests(
        db, workspace_id=workspace_id, status=status, source_type=source_type, limit=limit, offset=offset
    )
    return ApprovalRequestListOut(
        items=[ApprovalRequestOut.from_model(i) for i in items], total=total, limit=limit, offset=offset
    )


@router.get("/{request_id}", response_model=ApprovalRequestOut)
def get_approval_request(
    workspace_id: str = Path(...),
    request_id: str = Path(...),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    require_action(principal, "approval:read")

    try:
        req = approval_service.get_request(db, workspace_id=workspace_id, request_id=request_id)
    except approval_service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return ApprovalRequestOut.from_model(req)


def _handle_decision(
    *,
    db: Session,
    workspace_id: str,
    request_id: str,
    principal: Principal,
    required_action: str,
    action_name: str,
    endpoint_suffix: str,
    request_body: dict,
    idempotency_key: str | None,
    apply_fn,
):
    require_action(principal, required_action)

    endpoint = f"POST /approval-requests/{request_id}/{endpoint_suffix}"

    cached = _idempotency_lookup(
        db, workspace_id=workspace_id, endpoint=endpoint, idempotency_key=idempotency_key, body=request_body
    )
    if cached is not None:
        status_code, cached_body = cached
        return JSONResponse(status_code=status_code, content=cached_body)

    try:
        req = apply_fn()
        response_body = jsonable_encoder(ApprovalRequestOut.from_model(req))
        _idempotency_store(
            db,
            workspace_id=workspace_id,
            endpoint=endpoint,
            idempotency_key=idempotency_key,
            request_body=request_body,
            response_status=200,
            response_body=response_body,
        )
        db.commit()
    except approval_service.NotFoundError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except approval_service.AlreadyFinalizedError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Approval request cannot be {action_name}: already finalized as '{exc.current_status}'",
        ) from exc
    except Exception:
        db.rollback()
        raise

    return JSONResponse(status_code=200, content=response_body)


@router.post("/{request_id}/approve", response_model=None)
def approve_approval_request(
    body: ApproveDecision,
    workspace_id: str = Path(...),
    request_id: str = Path(...),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    return _handle_decision(
        db=db,
        workspace_id=workspace_id,
        request_id=request_id,
        principal=principal,
        required_action="approval:decide",
        action_name="approved",
        endpoint_suffix="approve",
        request_body=body.model_dump(),
        idempotency_key=idempotency_key,
        apply_fn=lambda: approval_service.approve_request(
            db,
            workspace_id=workspace_id,
            request_id=request_id,
            actor_user_id=principal.user_id,
            comment=body.comment,
        ),
    )


@router.post("/{request_id}/reject", response_model=None)
def reject_approval_request(
    body: RejectDecision,
    workspace_id: str = Path(...),
    request_id: str = Path(...),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    return _handle_decision(
        db=db,
        workspace_id=workspace_id,
        request_id=request_id,
        principal=principal,
        required_action="approval:decide",
        action_name="rejected",
        endpoint_suffix="reject",
        request_body=body.model_dump(),
        idempotency_key=idempotency_key,
        apply_fn=lambda: approval_service.reject_request(
            db,
            workspace_id=workspace_id,
            request_id=request_id,
            actor_user_id=principal.user_id,
            reason=body.reason,
        ),
    )


@router.post("/{request_id}/cancel", response_model=None)
def cancel_approval_request(
    body: CancelDecision,
    workspace_id: str = Path(...),
    request_id: str = Path(...),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    return _handle_decision(
        db=db,
        workspace_id=workspace_id,
        request_id=request_id,
        principal=principal,
        required_action="approval:cancel",
        action_name="cancelled",
        endpoint_suffix="cancel",
        request_body=body.model_dump(),
        idempotency_key=idempotency_key,
        apply_fn=lambda: approval_service.cancel_request(
            db,
            workspace_id=workspace_id,
            request_id=request_id,
            actor_user_id=principal.user_id,
            reason=body.reason,
        ),
    )
