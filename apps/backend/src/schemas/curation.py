"""Curation workflow Pydantic schemas for API validation."""
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.models.curation import CurationActionType, DraftStatus


class DraftCreateRequest(BaseModel):
    """Schema for creating a new market draft."""

    draft_data: dict[str, Any] = Field(..., description="Full market specification as JSON")
    ai_model_used: str | None = None
    ai_generation_metadata: dict[str, Any] | None = None
    conversation_history: list[dict[str, Any]] | None = None


class DraftUpdateRequest(BaseModel):
    """Schema for updating a draft (creator edits after changes requested)."""

    draft_data: dict[str, Any]
    curator_response: str | None = None  # Response to curator feedback


class DraftApproveRequest(BaseModel):
    """Schema for curator approval action."""

    curator_notes: str | None = None
    deploy_immediately: bool = Field(
        default=False,
        description=(
            "Not implemented yet: true returns HTTP 501 and leaves the draft unchanged."
        ),
    )


class DraftRequestChangesRequest(BaseModel):
    """Schema for curator requesting changes."""

    requested_changes: dict[str, Any] = Field(
        ..., description="Structured change requests by field"
    )
    curator_notes: str = Field(..., min_length=10)


class DraftResponse(BaseModel):
    """Draft response for detail view."""

    id: UUID
    creator_id: UUID
    creator_wallet: str
    draft_data: dict[str, Any]
    status: DraftStatus
    assigned_curator_id: UUID | None
    assigned_curator_name: str | None

    # AI metadata
    ai_model_used: str | None
    ai_generation_metadata: dict[str, Any] | None

    # Quality scores
    quality_score: float | None
    safety_score: float | None
    clarity_score: float | None

    # Validation
    validation_errors: list[dict[str, Any]]
    validation_warnings: list[dict[str, Any]]

    # Curator feedback
    curator_notes: str | None
    requested_changes: dict[str, Any] | None

    # Version
    version: int
    parent_draft_id: UUID | None

    # Timestamps
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None
    reviewed_at: datetime | None
    approved_at: datetime | None
    deployed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class DraftListResponse(BaseModel):
    """Compact draft response for curator queue and creator dashboard."""

    id: UUID
    creator_wallet: str
    question_text: str  # Extracted from draft_data
    status: DraftStatus
    assigned_curator_name: str | None
    quality_score: float | None
    version: int
    created_at: datetime
    submitted_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class CurationActionCreate(BaseModel):
    """Schema for creating a curation action."""

    draft_id: UUID
    action_type: CurationActionType
    comment: str | None = None
    field_changes: dict[str, dict[str, Any]] | None = None
    metadata: dict[str, Any] | None = None


class CurationActionResponse(BaseModel):
    """Curation action response."""

    id: UUID
    draft_id: UUID
    actor_id: UUID
    actor_wallet: str
    action_type: CurationActionType
    comment: str | None
    field_changes: dict[str, dict[str, Any]] | None
    metadata: dict[str, Any] | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CuratorStats(BaseModel):
    """Curator performance statistics."""

    curator_id: UUID
    curator_name: str
    total_reviewed: int
    total_approved: int
    total_rejected: int
    avg_review_time_hours: float
    approval_rate: float
