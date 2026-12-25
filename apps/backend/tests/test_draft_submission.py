"""Draft submission, curator review and revision resubmission (#23, #21 and #75).

Runs against an in-memory SQLite database; no Postgres, Redis or API key needed.
"""

from decimal import Decimal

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
        return {
            "success": True,
            "job_id": "job-1",
            "draft": dict(DRAFT_DATA),
            "validation": None,
            "ai_model_used": "openai/gpt-6.2-sol",
            "ai_generation_metadata": {"provider": "openai", "model": "gpt-6.2-sol"},
        }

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
    assert draft.ai_model_used == "openai/gpt-6.2-sol"
    assert draft.ai_generation_metadata == {"provider": "openai", "model": "gpt-6.2-sol"}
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


async def test_approve_deploy_immediately_returns_501_without_deploying(creator, reviewer):
    draft = await MarketDraft.create(
        creator=creator,
        assigned_curator=reviewer,
        status=DraftStatus.IN_REVIEW,
        draft_data=DRAFT_DATA,
    )

    with pytest.raises(HTTPException) as exc:
        await curator.approve_draft(
            draft.id, DraftApproveRequest(deploy_immediately=True), reviewer
        )

    assert exc.value.status_code == 501
    assert "not implemented" in exc.value.detail.lower()
    await draft.refresh_from_db()
    assert draft.status == DraftStatus.IN_REVIEW
    assert draft.approved_at is None
    assert draft.deployed_at is None
    assert draft.market_id is None
    assert not await CurationAction.filter(draft=draft).exists()
    assert await Market.all().count() == 0


async def _submit_and_request_changes(creator, reviewer):
    """Create, submit, claim and send a draft back for changes."""
    draft = await create(creator)
    await drafts.submit_draft(draft.id, current_user=creator)
    await curator.claim_draft(draft.id, current_curator=reviewer)
    await curator.request_changes(
        draft.id, {"requested_changes": {"question_text": "Too vague"}}, current_curator=reviewer
    )
    return await MarketDraft.get(id=draft.id)


async def test_revision_records_submission_timestamp_and_submit_action(creator, reviewer):
    parent = await _submit_and_request_changes(creator, reviewer)
    new_data = {"question_text": "Will it rain in Lisbon on 2 March 2027?"}

    revision = await drafts.update_draft(
        parent.id, DraftUpdateRequest(draft_data=new_data), current_user=creator
    )

    assert revision.id != parent.id
    assert revision.status == DraftStatus.PENDING
    assert revision.submitted_at is not None
    assert revision.version == parent.version + 1
    assert revision.parent_draft_id == parent.id
    actions = await CurationAction.filter(draft_id=revision.id).prefetch_related("actor")
    assert [(a.action_type, a.actor.id) for a in actions] == [
        (CurationActionType.SUBMIT, creator.id)
    ]


async def test_revision_keeps_parent_content_feedback_and_history(creator, reviewer):
    parent = await _submit_and_request_changes(creator, reviewer)
    before = await MarketDraft.get(id=parent.id)
    actions_before = await CurationAction.filter(draft=parent).order_by("created_at")

    await drafts.update_draft(
        parent.id,
        DraftUpdateRequest(draft_data={"question_text": "Will it snow in Porto on 2 March 2027?"}),
        current_user=creator,
    )

    after = await MarketDraft.get(id=parent.id)
    assert after.status == before.status == DraftStatus.CHANGES_REQUESTED
    assert after.draft_data == before.draft_data
    assert after.requested_changes == before.requested_changes
    assert after.curator_notes == before.curator_notes
    assert after.reviewed_at == before.reviewed_at
    assert after.version == before.version
    actions_after = await CurationAction.filter(draft=parent).order_by("created_at")
    assert [a.id for a in actions_after] == [a.id for a in actions_before]
    assert {a.action_type for a in actions_after} == {
        CurationActionType.SUBMIT,
        CurationActionType.CLAIM,
        CurationActionType.REQUEST_CHANGES,
    }


async def test_revision_appears_in_queue_and_history_links_back(creator, reviewer):
    other = await create(creator)
    await drafts.submit_draft(other.id, current_user=creator)
    parent = await _submit_and_request_changes(creator, reviewer)

    revision = await drafts.update_draft(
        parent.id, DraftUpdateRequest(draft_data=DRAFT_DATA), current_user=creator
    )

    queue = await curator.get_curator_queue(
        status=None, assigned_to_me=False, limit=50, offset=0, current_curator=reviewer
    )
    pending = {item.id: item for item in queue if item.status == DraftStatus.PENDING}
    assert set(pending) == {revision.id, other.id}
    revision_row = await MarketDraft.get(id=revision.id)
    assert pending[revision.id].submitted_at == revision_row.submitted_at

    history = await curator.get_draft_history(revision.id, current_curator=reviewer)
    assert [v["id"] for v in history] == [str(revision.id), str(parent.id)]
    assert [v["version"] for v in history] == [revision.version, parent.version]


async def test_failed_submission_bookkeeping_rolls_back_revision(creator, reviewer, monkeypatch):
    parent = await _submit_and_request_changes(creator, reviewer)
    drafts_before = await MarketDraft.all().count()

    async def fail_create(**kwargs):
        raise RuntimeError("simulated audit write failure")

    monkeypatch.setattr(CurationAction, "create", fail_create)

    with pytest.raises(RuntimeError, match="simulated audit"):
        await drafts.update_draft(
            parent.id, DraftUpdateRequest(draft_data=DRAFT_DATA), current_user=creator
        )

    assert await MarketDraft.all().count() == drafts_before
    assert not await MarketDraft.filter(parent_draft=parent).exists()


async def _score_drafts(creator):
    """Drafts with zero, positive and missing validation scores."""
    zero = await MarketDraft.create(
        creator=creator,
        status=DraftStatus.PENDING,
        draft_data=DRAFT_DATA,
        quality_score=Decimal("0"),
        safety_score=Decimal("0"),
        clarity_score=Decimal("0"),
    )
    positive = await MarketDraft.create(
        creator=creator,
        status=DraftStatus.PENDING,
        draft_data=DRAFT_DATA,
        quality_score=Decimal("0.75"),
        safety_score=Decimal("0.5"),
        clarity_score=Decimal("0.9"),
    )
    missing = await MarketDraft.create(
        creator=creator,
        status=DraftStatus.PENDING,
        draft_data=DRAFT_DATA,
    )
    return zero, positive, missing


async def test_draft_responses_keep_zero_and_missing_validation_scores(creator, reviewer):
    zero, positive, missing = await _score_drafts(creator)
    expected = [(0.0, 0.0, 0.0), (0.75, 0.5, 0.9), (None, None, None)]

    creator_responses = [
        await drafts.build_draft_response(draft) for draft in (zero, positive, missing)
    ]
    assert [
        (r.quality_score, r.safety_score, r.clarity_score) for r in creator_responses
    ] == expected

    curator_responses = [
        await curator.build_draft_response_curator(draft, reviewer)
        for draft in (zero, positive, missing)
    ]
    assert [
        (r.quality_score, r.safety_score, r.clarity_score) for r in curator_responses
    ] == expected

    my_drafts = await drafts.list_my_drafts(
        status=None, limit=50, offset=0, current_user=creator
    )
    by_id = {item.id: item.quality_score for item in my_drafts}
    assert (by_id[zero.id], by_id[positive.id], by_id[missing.id]) == (0.0, 0.75, None)


async def test_curator_queue_and_history_keep_zero_validation_scores(creator, reviewer):
    zero, positive, missing = await _score_drafts(creator)

    queue = await curator.get_curator_queue(
        status=None, assigned_to_me=False, limit=50, offset=0, current_curator=reviewer
    )
    queue_scores = {item.id: item.quality_score for item in queue}
    assert (queue_scores[zero.id], queue_scores[positive.id], queue_scores[missing.id]) == (
        0.0,
        0.75,
        None,
    )

    history = {
        draft.id: await curator.get_draft_history(draft.id, current_curator=reviewer)
        for draft in (zero, positive, missing)
    }
    assert history[zero.id][0]["quality_score"] == 0.0
    assert history[positive.id][0]["quality_score"] == 0.75
    assert history[missing.id][0]["quality_score"] is None
