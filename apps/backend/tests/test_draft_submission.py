"""Drafts reach the curator queue only after the creator submits them (#23).

Runs against an in-memory SQLite database; no Postgres, Redis or API key needed.
"""

import httpx
import pytest
from fastapi import HTTPException
from tortoise import Tortoise

from src.api.v1 import ai_generation, curator, drafts
from src.main import app
from src.models.curation import CurationAction, CurationActionType, DraftStatus, MarketDraft
from src.models.user import User
from src.schemas.curation import DraftCreateRequest, DraftUpdateRequest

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
