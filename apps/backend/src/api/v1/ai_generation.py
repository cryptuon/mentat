"""AI generation endpoints for market creation."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from mentat_agents.orchestrator import MarketCreationOrchestrator
from mentat_agents.types import MarketTopic as AIMarketTopic
from pydantic import BaseModel, Field

from src.api.v1.drafts import mark_submitted
from src.middleware.auth import get_current_user
from src.middleware.rate_limit import rate_limit_ai_generation
from src.models.curation import DraftStatus, MarketDraft
from src.models.user import User

router = APIRouter()


class MarketTopicInput(BaseModel):
    """Topic payload for draft generation."""

    category: str = Field(default="", max_length=100)
    keywords: list[Annotated[str, Field(max_length=100)]] = Field(
        default_factory=list, max_length=20
    )
    context: str = Field(default="", max_length=2000)


class MarketTopicRequest(BaseModel):
    """Request to generate market from topic."""

    topic: MarketTopicInput
    deadline_days: int = 30
    auto_submit: bool = False


class GenerateDraftResponse(BaseModel):
    """Response from draft generation."""

    success: bool
    job_id: str
    draft: dict | None = None
    validation: dict | None = None
    submitted: bool = False
    draft_id: str | None = None
    errors: list[str] = []


@router.post(
    "/generate-draft",
    response_model=GenerateDraftResponse,
    dependencies=[Depends(rate_limit_ai_generation)],
)
async def generate_draft(
    request: MarketTopicRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Generate a market draft using AI agents.

    This endpoint orchestrates the Scout, Draft, and Validator agents
    to create a complete market specification.
    """
    try:
        # Convert request to AI topic
        topic = AIMarketTopic(
            category=request.topic.category,
            keywords=request.topic.keywords,
            context=request.topic.context,
        )

        orchestrator = await asyncio.to_thread(MarketCreationOrchestrator)
        try:
            result = await orchestrator.create_market_draft(
                topic=topic,
                user_id=str(current_user.id),
                deadline_days=request.deadline_days,
                auto_submit=False,  # We'll handle submission separately
            )
        finally:
            await orchestrator.close()

        # If successful and we have a draft, create it in the database
        if result["success"] and result["draft"]:
            draft = await MarketDraft.create(
                creator=current_user,
                draft_data=result["draft"],
                ai_model_used=result.get("ai_model_used"),
                ai_generation_metadata=result.get("ai_generation_metadata", {}),
                status=DraftStatus.DRAFT,
                quality_score=result["validation"]["quality_score"]
                if result["validation"]
                else None,
                safety_score=result["validation"]["safety_score"] if result["validation"] else None,
                clarity_score=result["validation"]["clarity_score"]
                if result["validation"]
                else None,
                validation_errors=result["validation"]["errors"] if result["validation"] else [],
                validation_warnings=result["validation"]["warnings"]
                if result["validation"]
                else [],
            )

            result["draft_id"] = str(draft.id)
            # The draft reaches the curator queue only when the creator submits it.
            result["submitted"] = (
                await mark_submitted(draft, current_user) if request.auto_submit else False
            )

        return GenerateDraftResponse(**result)

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate draft: {str(e)}",
        )


@router.post("/refine-draft")
async def refine_draft(
    draft_data: dict,
    feedback: str,
    current_user: User = Depends(get_current_user),
):
    """
    Refine an existing draft based on user feedback.

    TODO: Implement refinement logic with AI agents.
    """
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Draft refinement coming soon",
    )


@router.post("/validate-draft")
async def validate_draft(
    draft_data: dict,
    current_user: User = Depends(get_current_user),
):
    """
    Validate a draft without regenerating.

    TODO: Implement validation-only logic.
    """
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Validation-only endpoint coming soon",
    )
