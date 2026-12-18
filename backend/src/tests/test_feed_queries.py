"""KAN-63: indexes exist, and a feed page costs a fixed number of queries.

mongomock has no `$unionWith`, so `channel=all` is only covered for one channel.
"""

import asyncio
from collections import Counter

import pytest
from fastapi.testclient import TestClient
from mongomock.collection import Collection

from src.infrastructure.mongo import ensure_indexes
from src.main import app
from src.tests.conftest import make_message


def seed(db, coro_factory) -> TestClient:
    asyncio.run(coro_factory())
    return TestClient(app)


def index_keys(info: dict) -> dict[str, bool]:
    """Map leading field -> is unique, for every index except _id."""
    return {
        index["key"][0][0]: bool(index.get("unique"))
        for name, index in info.items()
        if name != "_id_"
    }


# ---- indexes ---------------------------------------------------------------


async def test_ensure_indexes_creates_all_indexes_and_is_repeatable(db):
    await db["channels"].insert_one({"name": "chan"})

    await ensure_indexes(db)
    await ensure_indexes(db)

    assert index_keys(await db["chan"].index_information()) == {
        "message_id": True,
        "posted_at": False,
        "reply_to_msg_id": False,
        "grouped_id": False,
    }
    assert index_keys(await db["users"].index_information()) == {
        "user_id": True,
        "keywords": False,
    }


async def test_duplicates_fall_back_to_a_plain_index(db):
    await db["channels"].insert_one({"name": "chan"})
    await db["chan"].insert_many([make_message("chan", 1, "a") for _ in range(2)])

    await ensure_indexes(db)

    assert index_keys(await db["chan"].index_information())["message_id"] is False
    assert await db["chan"].count_documents({}) == 2


# ---- feed ------------------------------------------------------------------


def test_has_replies_flag(client):
    items = client.get("/api/items", params={"channel": "chan_a"}).json()["items"]
    assert {i["message_id"]: i["is_has_replies"] for i in items} == {
        1: True,
        2: False,
        3: False,
    }


def test_feed_is_newest_first_and_paginated(client):
    def page(number: int) -> dict:
        params = {"channel": "chan_a", "page": number, "page_size": 2}
        return client.get("/api/items", params=params).json()

    assert [i["message_id"] for i in page(1)["items"]] == [3, 2]
    assert [i["message_id"] for i in page(2)["items"]] == [1]
    assert page(3)["items"] == []
    assert [page(n)["total"] for n in (1, 3)] == [3, 3]
    assert page(1)["total_pages"] == 2


def test_ads_posted_in_the_same_second_keep_their_order_across_pages(db):
    async def insert() -> None:
        ads = [make_message("chan", i, "ad") for i in (2, 4, 1, 3)]
        await db["channels"].insert_one({"name": "chan"})
        await db["chan"].insert_many(
            [ad | {"posted_at": ads[0]["posted_at"]} for ad in ads]
        )

    api = seed(db, insert)
    ids = []
    for page in (1, 2):
        params = {"channel": "chan", "page": page, "page_size": 2}
        resp = api.get("/api/items", params=params)
        ids += [i["message_id"] for i in resp.json()["items"]]

    assert ids == [4, 3, 2, 1]


@pytest.mark.parametrize("params", [{"page": 0}, {"page_size": 0}, {"page_size": 101}])
def test_out_of_range_paging_is_rejected(client, params):
    resp = client.get("/api/items", params={"channel": "chan_a", **params})
    assert resp.status_code == 422


def test_query_count_does_not_depend_on_page_size(db, monkeypatch):
    async def insert() -> None:
        await db["channels"].insert_one({"name": "chan"})
        await db["chan"].insert_many(
            [make_message("chan", i, f"ad {i}") for i in range(1, 31)]
        )

    api = seed(db, insert)
    calls: Counter = Counter()

    for name in ("find", "aggregate", "count_documents"):
        original = getattr(Collection, name)

        def counted(self, *args, _original=original, _name=name, **kwargs):
            calls[_name] += 1
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(Collection, name, counted)

    def queries(page_size: int) -> int:
        calls.clear()
        resp = api.get("/api/items", params={"channel": "all", "page_size": page_size})
        assert len(resp.json()["items"]) == page_size
        return calls.total()

    # mongomock makes extra internal calls, so only equality is meaningful here.
    assert queries(1) == queries(30)


# ---- replies ---------------------------------------------------------------


def test_replies_include_nested_ones_oldest_first(db):
    async def insert() -> None:
        def reply(message_id: int, parent: int) -> dict:
            return make_message(
                "chan", message_id, "re", reply_to_msg_id=parent, is_reply=True
            )

        await db["channels"].insert_one({"name": "chan"})
        await db["chan"].insert_many(
            [
                make_message("chan", 1, "ad"),
                make_message("chan", 2, "other ad"),
                reply(6, 3),
                reply(3, 1),
                reply(4, 1),
                reply(5, 2),
            ]
        )

    api = seed(db, insert)
    replies = api.get("/api/chan/1/replies").json()
    assert [r["message_id"] for r in replies] == [3, 4, 6]
    assert api.get("/api/chan/99/replies").status_code == 404
