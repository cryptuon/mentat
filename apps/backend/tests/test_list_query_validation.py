"""List endpoints reject bad sort and paging values with 422 (no database required).

The TestClient is not entered as a context manager, so the lifespan (and
init_db) never runs. FastAPI validates query parameters before a handler
runs, so these requests never reach the database.
"""
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from src.main import app, settings
from src.middleware.auth import get_current_curator, get_current_user

PREFIX = settings.api_v1_prefix
LIST_ENDPOINTS = [
    f"{PREFIX}/markets/",
    f"{PREFIX}/markets/user/someone",
    f"{PREFIX}/drafts/",
    f"{PREFIX}/curator/queue",
]


@pytest.fixture
def client():
    user = MagicMock()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_current_curator] = lambda: user
    yield TestClient(app)
    app.dependency_overrides.clear()


def _bad_params(response) -> set[str]:
    assert response.status_code == 422, response.text
    return {err["loc"][-1] for err in response.json()["detail"]}


@pytest.mark.parametrize(
    "params,field",
    [
        ({"sort_by": "foo"}, "sort_by"),
        ({"sort_by": "creator_id"}, "sort_by"),
        ({"sort_by": "-created_at"}, "sort_by"),
        ({"order": "sideways"}, "order"),
        ({"order": "DESC"}, "order"),
    ],
)
def test_markets_rejects_unknown_sort_field_or_order(client, params, field):
    response = client.get(f"{PREFIX}/markets/", params=params)
    assert _bad_params(response) == {field}


@pytest.mark.parametrize("path", LIST_ENDPOINTS)
@pytest.mark.parametrize(
    "params,field",
    [
        ({"limit": 0}, "limit"),
        ({"limit": -5}, "limit"),
        ({"limit": 101}, "limit"),
        ({"offset": -1}, "offset"),
    ],
)
def test_list_endpoints_reject_out_of_range_paging(client, path, params, field):
    response = client.get(path, params=params)
    assert _bad_params(response) == {field}


def test_openapi_lists_the_allowed_sort_fields_and_orders():
    operation = app.openapi()["paths"][f"{PREFIX}/markets/"]["get"]
    schemas = {p["name"]: p["schema"] for p in operation["parameters"]}
    assert schemas["sort_by"]["enum"] == [
        "created_at",
        "resolution_deadline",
        "total_volume",
        "total_liquidity",
        "unique_traders",
    ]
    assert schemas["order"]["enum"] == ["asc", "desc"]
    assert schemas["limit"]["minimum"] == 1
    assert schemas["offset"]["minimum"] == 0
