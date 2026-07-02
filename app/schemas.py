from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


def _as_utc(value: datetime | None) -> datetime | None:
    """SQLite has no native timezone type, so datetimes read back from it are
    naive even though they were written as UTC. Normalize here so API
    responses are always unambiguous ISO-8601 with an explicit offset."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value

SourceTypeLiteral = Literal["publication", "scenario", "edit", "external"]
StatusLiteral = Literal["pending", "approved", "rejected", "cancelled"]


class ApprovalRequestCreate(BaseModel):
    sourceType: SourceTypeLiteral
    sourceId: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=500)
    description: Optional[str] = Field(default=None, max_length=5000)
    reviewerUserIds: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("reviewerUserIds")
    @classmethod
    def _no_blank_reviewer_ids(cls, v: list[str]) -> list[str]:
        for item in v:
            if not item or not item.strip():
                raise ValueError("reviewerUserIds must not contain blank ids")
        return v


class ApproveDecision(BaseModel):
    comment: Optional[str] = Field(default=None, max_length=5000)


class RejectDecision(BaseModel):
    reason: str = Field(min_length=1, max_length=5000)


class CancelDecision(BaseModel):
    reason: str = Field(min_length=1, max_length=5000)


class ApprovalRequestOut(BaseModel):
    id: str
    workspaceId: str
    sourceType: str
    sourceId: str
    title: str
    description: Optional[str]
    reviewerUserIds: list[str]
    status: str
    createdBy: str
    createdAt: datetime
    updatedAt: datetime
    decidedBy: Optional[str] = None
    decidedAt: Optional[datetime] = None
    decisionNote: Optional[str] = None

    model_config = {"from_attributes": True}

    @classmethod
    def from_model(cls, obj) -> "ApprovalRequestOut":
        return cls(
            id=obj.id,
            workspaceId=obj.workspace_id,
            sourceType=obj.source_type.value if hasattr(obj.source_type, "value") else obj.source_type,
            sourceId=obj.source_id,
            title=obj.title,
            description=obj.description,
            reviewerUserIds=obj.reviewer_user_ids or [],
            status=obj.status.value if hasattr(obj.status, "value") else obj.status,
            createdBy=obj.created_by,
            createdAt=_as_utc(obj.created_at),
            updatedAt=_as_utc(obj.updated_at),
            decidedBy=obj.decided_by,
            decidedAt=_as_utc(obj.decided_at),
            decisionNote=obj.decision_note,
        )


class ApprovalRequestListOut(BaseModel):
    items: list[ApprovalRequestOut]
    total: int
    limit: int
    offset: int


class ErrorOut(BaseModel):
    error: str
    message: str
