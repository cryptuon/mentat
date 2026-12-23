"""Draft submission and curator review (#23 and #21).

Runs against an in-memory SQLite database; no Postgres, Redis or API key needed.
"""

import httpx
import pytest
from fastapi import HTTPException
from tortoise import Tortoise
from tortoise.exceptions import IntegrityError

from src.api.v1 import ai_generation, curator, drafts
from src.main import app
from src.models.curation import CurationAction, CurationActionType, DraftStatus, MarketDraft
from src.models.market import Market
from src.models.user import User
from src.schemas.curation import DraftApproveRequest, DraftCreateRequest, DraftUpdateRequest

DRAFT_DATA = {"question_text": "Will it rain in Lisbon on 1 March 2027?"}


@pytest.fixture
async def db():
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={"models": ["src.models.user", "src.models.market", "src.models.curation"]},
    )
    await Tortoise.generate_schemas()
    yield
    await Tortoise.close_connections()


@pytest.fixture
async def creator(db):
    return await User.create(wallet_address="Creator1111111111111111111111111111111111111")


@pytest.fixture
async def reviewer(db):
    return await User.create(
        wallet_address="Curator1111111111111111111111111111111111111", is_curator=True
    )


async def queue_ids(reviewer: User) -> set:
    items = await curator.get_curator_queue(
        status=None, assigned_to_me=False, limit=50, offset=0, current_curator=reviewer
    )
    return {item.id for item in items}


async def create(creator: User):
    return await drafts.create_draft(
        DraftCreateRequest(draft_data=DRAFT_DATA), current_user=creator
    )


async def test_new_draft_is_not_in_curator_queue(creator, reviewer):
    created = await create(creator)

    assert created.status == DraftStatus.DRAFT
    assert created.submitted_at is None
    assert created.id not in await queue_ids(reviewer)


async def test_submit_moves_draft_to_queue_and_records_action(creator, reviewer):
    created = await create(creator)

    submitted = await drafts.submit_draft(created.id, current_user=creator)

    assert submitted.status == DraftStatus.PENDING
    assert submitted.submitted_at is not None
    assert created.id in await queue_ids(reviewer)
    actions = await CurationAction.filter(draft_id=created.id)
    assert [a.action_type for a in actions] == [CurationActionType.SUBMIT]


async def test_submitting_twice_returns_400(creator):
    created = await create(creator)
    await drafts.submit_draft(created.id, current_user=creator)

    with pytest.raises(HTTPException) as exc:
        await drafts.submit_draft(created.id, current_user=creator)

    assert exc.value.status_code == 400
    assert await CurationAction.filter(draft_id=created.id).count() == 1


async def test_only_creator_can_submit(creator, reviewer):
    created = await create(creator)

    with pytest.raises(HTTPException) as exc:
        await drafts.submit_draft(created.id, current_user=reviewer)

    assert exc.value.status_code == 403
    assert (await MarketDraft.get(id=created.id)).status == DraftStatus.DRAFT


async def test_unsubmitted_draft_is_edited_in_place(creator):
    created = await create(creator)
    new_data = {"question_text": "Will it rain in Porto on 1 March 2027?"}

    updated = await drafts.update_draft(
        created.id, DraftUpdateRequest(draft_data=new_data), current_user=creator
    )

    assert updated.id == created.id
    assert updated.version == created.version
    assert updated.status == DraftStatus.DRAFT
    assert updated.draft_data == new_data


async def test_submitted_draft_cannot_be_edited(creator):
    created = await create(creator)
    await drafts.submit_draft(created.id, current_user=creator)

    with pytest.raises(HTTPException) as exc:
        await drafts.update_draft(
            created.id, DraftUpdateRequest(draft_data=DRAFT_DATA), current_user=creator
        )

    assert exc.value.status_code == 400


@pytest.mark.parametrize("auto_submit", [False, True])
async def test_generated_draft_is_submitted_only_on_request(
    creator, reviewer, monkeypatch, auto_submit
):
    async def stub_generate(self, *, topic, user_id, deadline_days, auto_submit):
        assert topic.category == "weather"
        assert user_id == str(creator.id)
        assert auto_submit is False
        return {"success": True, "job_id": "job-1", "draft": dict(DRAFT_DATA), "validation": None}

    monkeypatch.setattr(
        ai_generation.MarketCreationOrchestrator, "create_market_draft", stub_generate
    )
    monkeypatch.setitem(app.dependency_overrides, ai_generation.get_current_user, lambda: creator)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/ai/generate-draft",
            json={"topic": {"category": "weather"}, "auto_submit": auto_submit},
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["job_id"] == "job-1"
    draft = await MarketDraft.get(id=result["draft_id"])
    assert result["submitted"] is auto_submit
    assert draft.status == (DraftStatus.PENDING if auto_submit else DraftStatus.DRAFT)
    assert (draft.id in await queue_ids(reviewer)) is auto_submit


@pytest.mark.parametrize("owner", ["other", "self", "unassigned"])
@pytest.mark.parametrize(
    ("review", "body"),
    [
        (curator.approve_draft, DraftApproveRequest()),
        (curator.request_changes, {}),
        (curator.reject_draft, {}),
    ],
)
async def test_review_requires_independent_assignee(creator, reviewer, owner, review, body):
    other = await User.create(wallet_address="Other", is_curator=True)
    draft = await MarketDraft.create(
        creator=reviewer if owner == "self" else creator,
        assigned_curator={"self": reviewer, "other": other, "unassigned": None}[owner],
        status=DraftStatus.IN_REVIEW,
        draft_data=DRAFT_DATA,
    )
    with pytest.raises(HTTPException) as exc:
        await review(draft.id, body, reviewer)
    assert exc.value.status_code == 403
    await draft.refresh_from_db()
    assert draft.status == DraftStatus.IN_REVIEW
    assert not await CurationAction.filter(draft=draft).exists()


async def test_creator_cannot_claim(reviewer):
    draft = await MarketDraft.create(
        creator=reviewer, status=DraftStatus.PENDING, draft_data=DRAFT_DATA
    )
    with pytest.raises(HTTPException) as exc:
        await curator.claim_draft(draft.id, reviewer)
    assert exc.value.status_code == 403
    result = await curator.bulk_claim_drafts([draft.id], reviewer)
    assert result["failed"][0]["id"] == str(draft.id)
    await draft.refresh_from_db()
    assert draft.status == DraftStatus.PENDING
    assert draft.assigned_curator_id is None
    assert not await CurationAction.filter(draft=draft).exists()


@pytest.mark.parametrize("review", [curator.bulk_approve_drafts, curator.bulk_reject_drafts])
async def test_bulk_review_refuses_self_and_other_claims(creator, reviewer, review):
    other = await User.create(wallet_address="Other", is_curator=True)
    ids = []
    for author, assignee in [(reviewer, reviewer), (creator, other)]:
        draft = await MarketDraft.create(
            creator=author,
            assigned_curator=assignee,
            status=DraftStatus.IN_REVIEW,
            draft_data=DRAFT_DATA,
        )
        ids.append(draft.id)
    result = await review(ids, current_curator=reviewer)
    assert not result["success"]
    assert [item["id"] for item in result["failed"]] == list(map(str, ids))
    assert await MarketDraft.filter(status=DraftStatus.IN_REVIEW).count() == 2
    assert not await CurationAction.all().exists()


@pytest.mark.parametrize("bulk", [False, True])
async def test_approval_rolls_back_only_failed_draft(creator, reviewer, bulk):
    # A missing outcome label fails after the market has been inserted.
    draft = await MarketDraft.create(
        creator=creator,
        assigned_curator=reviewer,
        status=DraftStatus.IN_REVIEW,
        draft_data={**DRAFT_DATA, "outcomes": [{}]},
    )
    if bulk:
        valid = await MarketDraft.create(
            creator=creator,
            assigned_curator=reviewer,
            status=DraftStatus.IN_REVIEW,
            draft_data=DRAFT_DATA,
        )
        result = await curator.bulk_approve_drafts([draft.id, valid.id], current_curator=reviewer)
        assert [item["id"] for item in result["failed"]] == [str(draft.id)]
        assert result["success"] == [str(valid.id)]
        await valid.refresh_from_db()
        assert valid.status == DraftStatus.APPROVED
        assert valid.market_id is not None
        assert (
            await CurationAction.filter(draft=valid, action_type=CurationActionType.APPROVE).count()
            == 1
        )
    else:
        with pytest.raises((ValueError, IntegrityError)):
            await curator.approve_draft(draft.id, DraftApproveRequest(), reviewer)

    await draft.refresh_from_db()
    assert draft.status == DraftStatus.IN_REVIEW
    assert draft.approved_at is None
    assert draft.market_id is None
    assert not await CurationAction.filter(draft=draft).exists()
    assert await Market.all().count() == (1 if bulk else 0)
