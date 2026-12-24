"""Market response builders reuse prefetched relations (#76).

Runs against an in-memory SQLite database; no Postgres, Redis or API key needed.
"""

import pytest
from tortoise import Tortoise

from src.api.v1 import markets
from src.models.market import Market, MarketOutcome, MarketResolutionSource, MarketState
from src.models.user import User


@pytest.fixture
async def db():
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={"models": ["src.models.user", "src.models.market"]},
    )
    await Tortoise.generate_schemas()
    yield
    await Tortoise.close_connections()


@pytest.fixture
async def creator(db):
    return await User.create(wallet_address="Creator1111111111111111111111111111111111111")


def _count_queries() -> dict[str, int]:
    """Wrap the DB connection's execute_query to count round-trips."""
    connection = Tortoise.get_connection("default")
    real_execute = connection.execute_query
    counter = {"n": 0}

    async def counting(query: str, values: list | None = None):
        counter["n"] += 1
        return await real_execute(query, values)

    connection.execute_query = counting  # type: ignore[method-assign]
    return counter


async def make_market(creator: User, *, question: str) -> Market:
    market = await Market.create(creator=creator, question_text=question, state=MarketState.ACTIVE)
    # Insert in reverse display order so responses prove ordering comes from display_order.
    for order in (2, 1, 0):
        await MarketOutcome.create(
            market=market,
            label=f"O{order}",
            payout_weight=0.75 if order == 0 else 0.0,
            current_probability=60.0,
            current_price=0.6,
            display_order=order,
        )
    # Insert sources out of priority order; responses must come back by priority.
    for priority in (2, 0, 1):
        await MarketResolutionSource.create(
            market=market,
            source_url=f"https://source.example/{priority}",
            source_type="api",
            priority=priority,
            min_confirmations=1 + priority,
        )
    return market


async def test_list_markets_query_count_is_page_size_independent(creator):
    for i in range(3):
        await make_market(creator, question=f"Question {i}")

    counter = _count_queries()
    one = await markets.list_markets(
        state=None,
        tags=None,
        search=None,
        sort_by="created_at",
        order="desc",
        limit=1,
        offset=0,
        current_user=None,
    )
    single_page_count = counter["n"]
    assert len(one) == 1

    counter["n"] = 0
    all_three = await markets.list_markets(
        state=None,
        tags=None,
        search=None,
        sort_by="created_at",
        order="desc",
        limit=3,
        offset=0,
        current_user=None,
    )
    assert counter["n"] == single_page_count
    assert {m.question_text for m in all_three} == {"Question 0", "Question 1", "Question 2"}


async def test_get_user_markets_query_count_is_page_size_independent(creator):
    other = await User.create(wallet_address="Other111111111111111111111111111111111111111")
    for i in range(3):
        await make_market(creator, question=f"Question {i}")
    await make_market(other, question="Someone else's market")

    counter = _count_queries()
    one = await markets.get_user_markets(creator.wallet_address, limit=1, offset=0)
    single_page_count = counter["n"]
    assert len(one) == 1

    counter["n"] = 0
    all_mine = await markets.get_user_markets(creator.wallet_address, limit=50, offset=0)
    assert counter["n"] == single_page_count
    assert {m.question_text for m in all_mine} == {"Question 0", "Question 1", "Question 2"}


async def test_get_market_fetches_each_relation_once(creator):
    market = await make_market(creator, question="Detail market")

    counter = _count_queries()
    response = await markets.get_market(market.id, current_user=None)

    # One market row plus one prefetch per relation (outcomes, sources, creator).
    assert counter["n"] == 4
    assert response.id == market.id


async def test_list_response_contents_and_outcome_order(creator):
    market = await make_market(creator, question="Ordered market")

    [response] = await markets.list_markets(
        state=None,
        tags=None,
        search=None,
        sort_by="created_at",
        order="desc",
        limit=50,
        offset=0,
        current_user=None,
    )

    assert response.id == market.id
    assert response.market_id == market.market_id
    assert response.state == MarketState.ACTIVE
    assert response.creator_wallet == creator.wallet_address
    assert response.total_volume == 0.0
    assert response.total_liquidity == 0.0
    assert response.unique_traders == 0
    assert [o.label for o in response.outcomes] == ["O0", "O1", "O2"]
    assert [o.display_order for o in response.outcomes] == [0, 1, 2]
    assert response.outcomes[0].payout_weight == 0.75
    assert response.outcomes[1].current_probability == 60.0


async def test_get_market_preserves_outcome_and_source_order(creator):
    market = await make_market(creator, question="Detail order market")

    response = await markets.get_market(market.id, current_user=None)

    assert [o.label for o in response.outcomes] == ["O0", "O1", "O2"]
    assert [s.priority for s in response.resolution_sources] == [0, 1, 2]
    assert [s.source_url for s in response.resolution_sources] == [
        "https://source.example/0",
        "https://source.example/1",
        "https://source.example/2",
    ]
    assert [s.min_confirmations for s in response.resolution_sources] == [1, 2, 3]


async def test_list_and_user_list_responses_do_not_drift(creator):
    await make_market(creator, question="Shared conversion")

    listed = await markets.list_markets(
        state=None,
        tags=None,
        search=None,
        sort_by="created_at",
        order="desc",
        limit=50,
        offset=0,
        current_user=None,
    )
    from_user = await markets.get_user_markets(creator.wallet_address, limit=50, offset=0)

    assert [m.model_dump() for m in listed] == [m.model_dump() for m in from_user]


async def test_market_without_outcomes_serializes_empty_lists(creator):
    empty = await Market.create(
        creator=creator, question_text="Empty market", state=MarketState.ACTIVE
    )

    [listed] = await markets.list_markets(
        state=None,
        tags=None,
        search=None,
        sort_by="created_at",
        order="desc",
        limit=50,
        offset=0,
        current_user=None,
    )
    assert listed.id == empty.id
    assert listed.outcomes == []

    detail = await markets.get_market(empty.id, current_user=None)
    assert detail.outcomes == []
    assert detail.resolution_sources == []
