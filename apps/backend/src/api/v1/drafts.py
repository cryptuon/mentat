"""Draft endpoints for creator studio workflow."""
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from tortoise.transactions import in_transaction

from src.middleware.auth import get_current_user
from src.models.curation import CurationAction, CurationActionType, DraftStatus, MarketDraft
from src.models.user import User
from src.schemas.curation import (
    DraftCreateRequest,
    DraftListResponse,
    DraftResponse,
    DraftUpdateRequest,
)

router = APIRouter()


@router.post("/", response_model=DraftResponse, status_code=status.HTTP_201_CREATED)
async def create_draft(
    draft_data: DraftCreateRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Create a new market draft.
    Used by both web and mobile creator studio.
    """
    # Create draft
    draft = await MarketDraft.create(
        creator=current_user,
        draft_data=draft_data.draft_data,
        ai_model_used=draft_data.ai_model_used,
        ai_generation_metadata=draft_data.ai_generation_metadata,
        conversation_history=draft_data.conversation_history,
        status=DraftStatus.DRAFT,  # Curators see it only after submit_draft
    )

    # TODO: Trigger validation agent asynchronously
    # For now, return the draft without validation

    return await build_draft_response(draft)


@router.get("/", response_model=list[DraftListResponse])
async def list_my_drafts(
    status: DraftStatus | None = Query(None, description="Filter by status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
):
    """List current user's drafts."""
    query = MarketDraft.filter(creator=current_user)

    if status:
        query = query.filter(status=status)

    drafts = await query.order_by("-created_at").limit(limit).offset(offset).prefetch_related(
        "assigned_curator"
    )

    results = []
    for draft in drafts:
        question_text = draft.draft_data.get("question_text", "Untitled") if draft.draft_data else "Untitled"

        assigned_curator_name = None
        if draft.assigned_curator:
            assigned_curator_name = (
                draft.assigned_curator.username or draft.assigned_curator.wallet_address[:8]
            )

        results.append(
            DraftListResponse(
                id=draft.id,
                creator_wallet=current_user.wallet_address,
                question_text=question_text,
                status=draft.status,
                assigned_curator_name=assigned_curator_name,
                quality_score=float(draft.quality_score) if draft.quality_score is not None else None,
                version=draft.version,
                created_at=draft.created_at,
                submitted_at=draft.submitted_at,
            )
        )

    return results


@router.get("/{draft_id}", response_model=DraftResponse)
async def get_draft(
    draft_id: UUID,
    current_user: User = Depends(get_current_user),
):
    """Get draft details. Only accessible by creator or curators."""
    draft = await MarketDraft.get_or_none(id=draft_id).prefetch_related(
        "creator", "assigned_curator"
    )

    if not draft:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Draft not found",
        )

    # Check permissions
    if draft.creator.id != current_user.id and not current_user.is_curator:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view this draft",
        )

    return await build_draft_response(draft)


@router.patch("/{draft_id}", response_model=DraftResponse)
async def update_draft(
    draft_id: UUID,
    update_data: DraftUpdateRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Update draft.

    A draft that has not been submitted yet is edited in place. After a curator
    requested changes, the edit creates a new version that goes back to review.
    """
    draft = await MarketDraft.get_or_none(id=draft_id).prefetch_related("creator")

    if not draft:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Draft not found",
        )

    # Only creator can update
    if draft.creator.id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the creator can update this draft",
        )

    if draft.status == DraftStatus.DRAFT:
        # Not submitted yet: nobody has reviewed it, so no new version is needed.
        draft.draft_data = update_data.draft_data
        await draft.save()
        return await build_draft_response(draft)

    # Otherwise only after a curator requested changes
    if draft.status != DraftStatus.CHANGES_REQUESTED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Draft can only be edited before submission or after changes were requested",
        )

    # Create the new version and record its submission in one transaction, so a
    # failed audit write cannot leave a revision that was never "submitted".
    submitted_at = datetime.now(UTC)
    async with in_transaction():
        new_draft = await MarketDraft.create(
            creator=draft.creator,
            draft_data=update_data.draft_data,
            ai_model_used=draft.ai_model_used,
            ai_generation_metadata=draft.ai_generation_metadata,
            conversation_history=draft.conversation_history,
            status=DraftStatus.PENDING,
            version=draft.version + 1,
            parent_draft=draft,
            submitted_at=submitted_at,
        )
        await CurationAction.create(
            draft=new_draft,
            actor=current_user,
            action_type=CurationActionType.SUBMIT,
        )

    # TODO: Trigger validation agent

    return await build_draft_response(new_draft)


@router.post("/{draft_id}/submit", response_model=DraftResponse)
async def submit_draft(
    draft_id: UUID,
    current_user: User = Depends(get_current_user),
):
    """Submit draft for curator review."""
    draft = await MarketDraft.get_or_none(id=draft_id).prefetch_related("creator")

    if not draft:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Draft not found",
        )

    if draft.creator.id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the creator can submit this draft",
        )

    if not await mark_submitted(draft, current_user):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Draft has already been submitted",
        )

    # TODO: Notify curators (websocket/notification system)

    return await build_draft_response(draft)


async def mark_submitted(draft: MarketDraft, actor: User) -> bool:
    """
    Move a draft from DRAFT to PENDING (the curator queue) and record a SUBMIT action.

    The status check and the update are one conditional UPDATE, so two concurrent
    submissions cannot both succeed. Returns False if the draft was not in DRAFT.
    """
    submitted_at = datetime.now(UTC)
    updated = await MarketDraft.filter(id=draft.id, status=DraftStatus.DRAFT).update(
        status=DraftStatus.PENDING, submitted_at=submitted_at
    )
    if not updated:
        return False

    draft.status = DraftStatus.PENDING
    draft.submitted_at = submitted_at
    await CurationAction.create(draft=draft, actor=actor, action_type=CurationActionType.SUBMIT)
    return True


async def build_draft_response(draft: MarketDraft) -> DraftResponse:
    """Helper to build draft response."""
    await draft.fetch_related("creator", "assigned_curator")

    assigned_curator_id = None
    assigned_curator_name = None
    if draft.assigned_curator:
        assigned_curator_id = draft.assigned_curator.id
        assigned_curator_name = (
            draft.assigned_curator.username or draft.assigned_curator.wallet_address[:8]
        )

    return DraftResponse(
        id=draft.id,
        creator_id=draft.creator.id,
        creator_wallet=draft.creator.wallet_address,
        draft_data=draft.draft_data,
        status=draft.status,
        assigned_curator_id=assigned_curator_id,
        assigned_curator_name=assigned_curator_name,
        ai_model_used=draft.ai_model_used,
        ai_generation_metadata=draft.ai_generation_metadata,
        quality_score=float(draft.quality_score) if draft.quality_score is not None else None,
        safety_score=float(draft.safety_score) if draft.safety_score is not None else None,
        clarity_score=float(draft.clarity_score) if draft.clarity_score is not None else None,
        validation_errors=draft.validation_errors,
        validation_warnings=draft.validation_warnings,
        curator_notes=draft.curator_notes,
        requested_changes=draft.requested_changes,
        version=draft.version,
        parent_draft_id=draft.parent_draft_id,
        created_at=draft.created_at,
        updated_at=draft.updated_at,
        submitted_at=draft.submitted_at,
        reviewed_at=draft.reviewed_at,
        approved_at=draft.approved_at,
        deployed_at=draft.deployed_at,
    )
