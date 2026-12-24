"""Market endpoints for discovery, detail, and management."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from tortoise.expressions import Q

from src.middleware.auth import get_optional_user
from src.models.market import Market, MarketState
from src.models.user import User
from src.schemas.market import (
    MarketDetailResponse,
    MarketListResponse,
    MarketOutcomeResponse,
    ResolutionSourceResponse,
)

router = APIRouter()


# Columns the public listing may be ordered by.
MarketSortField = Literal[
    "created_at", "resolution_deadline", "total_volume", "total_liquidity", "unique_traders"
]


def _market_to_list_response(market: Market) -> MarketListResponse:
    """Serialize a market for list views from its prefetched outcomes and creator."""
    return MarketListResponse(
        id=market.id,
        market_id=market.market_id,
        question_text=market.question_text,
        summary=market.summary,
        topic_tags=market.topic_tags,
        state=market.state,
        outcomes=[MarketOutcomeResponse.model_validate(outcome) for outcome in market.outcomes],
        total_volume=float(market.total_volume),
        total_liquidity=float(market.total_liquidity),
        unique_traders=market.unique_traders,
        created_at=market.created_at,
        resolution_deadline=market.resolution_deadline,
        creator_wallet=market.creator.wallet_address,
    )


@router.get("/", response_model=list[MarketListResponse])
async def list_markets(
    state: MarketState | None = Query(None, description="Filter by state"),
    tags: str | None = Query(None, description="Comma-separated topic tags"),
    search: str | None = Query(None, description="Search in question text"),
    sort_by: MarketSortField = Query("created_at", description="Sort field"),
    order: Literal["asc", "desc"] = Query("desc", description="Sort order"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User | None = Depends(get_optional_user),
):
    """
    List markets with filtering and pagination.
    Works for both authenticated and unauthenticated users (mobile/web).
    """
    query = Market.filter()

    # Filter by state
    if state:
        query = query.filter(state=state)
    else:
        # Default: show active markets
        query = query.filter(state__in=[MarketState.ACTIVE, MarketState.LOCKED])

    # Filter by tags
    if tags:
        tag_list = [tag.strip() for tag in tags.split(",")]
        for tag in tag_list:
            query = query.filter(Q(topic_tags__contains=tag))

    # Search
    if search:
        query = query.filter(Q(question_text__icontains=search) | Q(summary__icontains=search))

    # Sort
    order_prefix = "-" if order == "desc" else ""
    query = query.order_by(f"{order_prefix}{sort_by}")

    # Paginate
    markets = await query.limit(limit).offset(offset).prefetch_related("outcomes", "creator")

    # Build responses from the prefetched relations (no per-market queries).
    return [_market_to_list_response(market) for market in markets]


@router.get("/{market_id}", response_model=MarketDetailResponse)
async def get_market(
    market_id: UUID,
    current_user: User | None = Depends(get_optional_user),
):
    """
    Get full market details by ID.
    Supports both mobile and web clients.
    """
    market = await Market.get_or_none(id=market_id).prefetch_related(
        "outcomes", "resolution_sources", "creator"
    )

    if not market:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Market not found",
        )

    # The prefetched relations already arrive in the model's default display/priority
    # order; consuming them avoids issuing the same queries again.
    outcome_responses = [
        MarketOutcomeResponse.model_validate(outcome) for outcome in market.outcomes
    ]
    source_responses = [
        ResolutionSourceResponse.model_validate(source) for source in market.resolution_sources
    ]

    return MarketDetailResponse(
        id=market.id,
        market_id=market.market_id,
        version=market.version,
        question_text=market.question_text,
        summary=market.summary,
        ai_rationale=market.ai_rationale,
        ai_rationale_hash=market.ai_rationale_hash,
        topic_tags=market.topic_tags,
        external_links=market.external_links,
        primary_sources=market.primary_sources,
        trigger_condition=market.trigger_condition,
        fallback_logic=market.fallback_logic,
        invalidation_clause=market.invalidation_clause,
        resolution_sources=source_responses,
        creator_stake=market.creator_stake,
        trading_fee_bps=market.trading_fee_bps,
        settlement_fee_bps=market.settlement_fee_bps,
        proof_bounty=market.proof_bounty,
        dispute_bond_minimum=market.dispute_bond_minimum,
        fee_split_lp_bps=market.fee_split_lp_bps,
        fee_split_creator_bps=market.fee_split_creator_bps,
        fee_split_treasury_bps=market.fee_split_treasury_bps,
        state=market.state,
        outcomes=outcome_responses,
        created_at=market.created_at,
        updated_at=market.updated_at,
        open_at=market.open_at,
        lock_at=market.lock_at,
        resolution_deadline=market.resolution_deadline,
        dispute_window_hours=market.dispute_window_hours,
        resolved_at=market.resolved_at,
        on_chain_address=market.on_chain_address,
        metadata_uri=market.metadata_uri,
        total_volume=float(market.total_volume),
        total_liquidity=float(market.total_liquidity),
        unique_traders=market.unique_traders,
        creator_wallet=market.creator.wallet_address,
    )


@router.get("/user/{wallet_address}", response_model=list[MarketListResponse])
async def get_user_markets(
    wallet_address: str,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get all markets created by a specific user."""
    user = await User.get_or_none(wallet_address=wallet_address)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    markets = (
        await Market.filter(creator=user)
        .order_by("-created_at")
        .limit(limit)
        .offset(offset)
        .prefetch_related("outcomes", "creator")
    )

    # Same conversion as list_markets so the two handlers cannot drift apart.
    return [_market_to_list_response(market) for market in markets]
