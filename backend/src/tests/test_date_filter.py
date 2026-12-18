"""KAN-62: date filters cover whole Dubai (UTC+4) days, both ends included."""

import asyncio
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from src.main import app
from src.tests.conftest import make_message

# message_id -> posted_at (UTC). Dubai's 12 October is 11 Oct 20:00 - 12 Oct 20:00 UTC.
POSTS = {
    1: datetime(2026, 10, 11, 19, 59, 59, tzinfo=UTC),  # 11 Oct 23:59 in Dubai
    2: datetime(2026, 10, 11, 20, 0, tzinfo=UTC),  # 12 Oct 00:00
    3: datetime(2026, 10, 12, 12, 0, tzinfo=UTC),  # 12 Oct 16:00
    4: datetime(2026, 10, 12, 19, 59, 59, tzinfo=UTC),  # 12 Oct 23:59
    5: datetime(2026, 10, 12, 20, 0, tzinfo=UTC),  # 13 Oct 00:00
}


@pytest.fixture
def dated_client(db) -> TestClient:
    async def seed() -> None:
        await db["channels"].insert_one({"name": "chan"})
        await db["chan"].insert_many(
            [
                make_message("chan", message_id, "ad") | {"posted_at": posted_at}
                for message_id, posted_at in POSTS.items()
            ]
        )

    asyncio.run(seed())
    return TestClient(app)


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"date_from": "2026-10-12", "date_to": "2026-10-12"}, {2, 3, 4}),
        ({"date_from": "2026-10-11", "date_to": "2026-10-12"}, {1, 2, 3, 4}),
        ({"date_to": "2026-10-12"}, {1, 2, 3, 4}),
        ({"date_from": "2026-10-12"}, {2, 3, 4, 5}),
        ({"date_from": "2026-10-14", "date_to": "2026-10-14"}, set()),
    ],
)
def test_date_filter_covers_whole_dubai_days(dated_client, params, expected):
    resp = dated_client.get("/api/items", params={"channel": "chan", **params})
    assert resp.status_code == 200
    assert {i["message_id"] for i in resp.json()["items"]} == expected


def test_invalid_date_is_rejected(dated_client):
    resp = dated_client.get("/api/items", params={"channel": "chan", "date_to": "x"})
    assert resp.status_code == 422
