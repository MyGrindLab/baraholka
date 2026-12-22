"""KAN-58: baseline tests for the API, monitor, notifications and bot.

Telegram, OpenAI and MongoDB are all replaced by test doubles.
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from src.core.categories import CATEGORIES
from src.infrastructure.mongo import MongoDBRepository, normalize_keyword
from src.services.monitor import ChannelMonitor
from src.services.notifications import NotificationService
from src.tg.bot import CATEGORY_IDS, SUBCATEGORY_IDS, SubscriptionBot

# ---- API -------------------------------------------------------------------


def test_channels_lists_registered_channels(client):
    resp = client.get("/api/channels")
    assert resp.status_code == 200
    assert [c["name"] for c in resp.json()] == ["chan_a", "chan_b"]


def test_categories(client):
    assert client.get("/api/categories").json() == CATEGORIES


def test_health_reports_database(client):
    assert client.get("/api/health").json() == {
        "database": "connected",
        "app_status": "running",
    }


def test_items_hide_replies_and_unclassified_ads(client, seeded_db):
    items = client.get("/api/items", params={"channel": "chan_a"}).json()["items"]
    assert [i["message_id"] for i in items] == [3, 2, 1]


# ---- keywords --------------------------------------------------------------


@pytest.mark.parametrize(
    ("keyword", "stem"),
    [
        ("Квартира", "квартир"),
        ("квартирами", "квартир"),
        ("  Диваны ", "диван"),
        ("авто", "авто"),  # too short to cut
        ("iphone", "iphone"),
    ],
)
def test_normalize_keyword(keyword, stem):
    assert normalize_keyword(keyword) == stem


@pytest.fixture
def service(db) -> NotificationService:
    instance = NotificationService.__new__(NotificationService)
    instance.bot = AsyncMock()
    instance.mongo = MongoDBRepository(db)
    return instance


def test_match_keywords_ignores_case_and_endings(service):
    keywords = ["квартира", "iphone", "велосипед"]
    matched = service._match_keywords("Сдам КВАРТИРУ и продам iPhone 15", keywords)
    assert matched == ["квартира", "iphone"]


# ---- notification links ----------------------------------------------------


@pytest.mark.parametrize(
    ("link", "channel", "expected"),
    [
        ("https://t.me/c/123/45", "chan", "https://t.me/chan/45"),
        ("https://t.me/c/123/45", "", "https://t.me/baraholka_dubai/45"),
        ("https://t.me/chan/45", "other", "https://t.me/chan/45"),
        ("", "chan", ""),
    ],
)
def test_convert_to_public_link(service, link, channel, expected):
    assert service._convert_to_public_link(link, channel) == expected


# ---- message grouping ------------------------------------------------------


def message(message_id: int, **extra) -> SimpleNamespace:
    fields = {
        "id": message_id,
        "text": f"text {message_id}",
        "peer_id": SimpleNamespace(channel_id=77),
        "reply_to_msg_id": None,
        "media": None,
        "grouped_id": None,
        "date": datetime(2025, 1, 1, tzinfo=UTC),
    }
    return SimpleNamespace(**(fields | extra))


async def test_group_messages_in_batches(db, monkeypatch):
    monitor = ChannelMonitor()
    telegram = AsyncMock()

    async def download(_media, file) -> None:
        file.write(b"raw")

    telegram.download_media.side_effect = download
    monitor._telegram_client = telegram
    monkeypatch.setattr(
        ChannelMonitor, "compress_and_resize_image", staticmethod(lambda _: b"img")
    )
    photo = SimpleNamespace()
    video = SimpleNamespace(video=True)

    items, replies = await monitor.group_messages_in_batches(
        [
            message(1, media=photo),
            message(2, grouped_id=9, media=photo),
            message(3, grouped_id=9, media=photo),
            message(4, reply_to_msg_id=1),
            message(5, media=video),
        ],
        "chan",
    )

    image = "data:image/jpeg;base64,aW1n"
    assert [(i["message_id"], i["submessage_ids"], i["media"]) for i in items] == [
        (1, [], [image]),
        (2, [3], [image, image]),
        (5, [], []),
    ]
    assert items[0]["tg_link"] == "https://t.me/c/77/1"
    assert [(r["message_id"], r["reply_to_msg_id"]) for r in replies] == [(4, 1)]


async def test_failed_image_download_keeps_the_message(db):
    monitor = ChannelMonitor()
    monitor._telegram_client = AsyncMock()
    monitor._telegram_client.download_media.side_effect = ConnectionError("down")

    items, _ = await monitor.group_messages_in_batches(
        [message(1, media=SimpleNamespace())], "chan"
    )
    assert [(i["message_id"], i["media"]) for i in items] == [(1, [])]


# ---- bot buttons -----------------------------------------------------------

CATEGORY = "Транспорт"
SUBCATEGORY = "Велосипеды и самокаты"
CAT_ID = CATEGORY_IDS[CATEGORY]
SUB_ID = SUBCATEGORY_IDS[CATEGORY][SUBCATEGORY]


@pytest.fixture
async def press(db):
    """Press an inline button as user 1 and return the stored user."""
    await db["channels"].insert_many([{"name": "chan_a"}, {"name": "chan_b"}])
    await db.users.insert_one(
        {"user_id": 1, "subscriptions": {}, "keywords": ["диван"], "channels": []}
    )
    bot = SubscriptionBot.__new__(SubscriptionBot)
    bot.mongo = MongoDBRepository(db)
    bot.application = None

    async def _press(data: str) -> dict:
        query = SimpleNamespace(
            data=data, answer=AsyncMock(), edit_message_text=AsyncMock(), message=None
        )
        update: Any = SimpleNamespace(
            effective_user=SimpleNamespace(id=1), message=None, callback_query=query
        )
        context: Any = SimpleNamespace(user_data={})
        await bot.handle_callback(update, context)
        return await db.users.find_one({"user_id": 1})

    return _press


async def test_subcategory_button_toggles_subscription(press):
    user = await press(f"ss_{CAT_ID}_{SUB_ID}")
    assert user["subscriptions"] == {CATEGORY: [SUBCATEGORY]}
    user = await press(f"ss_{CAT_ID}_{SUB_ID}")
    assert user["subscriptions"] == {}


async def test_select_all_and_clear_all_subcategories(press):
    user = await press(f"sa_{CAT_ID}")
    assert user["subscriptions"] == {CATEGORY: CATEGORIES[CATEGORY]}
    assert (await press(f"sn_{CAT_ID}"))["subscriptions"] == {}


async def test_select_all_keeps_what_is_already_selected(press):
    await press(f"ss_{CAT_ID}_{SUB_ID}")
    for _ in range(2):
        user = await press(f"sa_{CAT_ID}")
        assert set(user["subscriptions"][CATEGORY]) == set(CATEGORIES[CATEGORY])


@pytest.mark.parametrize("prefix", ["us", "notif"])
async def test_unsubscribe_buttons(press, prefix):
    await press(f"ss_{CAT_ID}_{SUB_ID}")
    user = await press(f"{prefix}_{CAT_ID}_{SUB_ID}")
    assert user["subscriptions"] == {}


async def test_unknown_category_in_notification_button_is_ignored(press):
    await press(f"ss_{CAT_ID}_{SUB_ID}")
    user = await press("notif_999_999")
    assert user["subscriptions"] == {CATEGORY: [SUBCATEGORY]}


@pytest.mark.parametrize("prefix", ["kw_remove", "kw_notif"])
async def test_remove_keyword_buttons(press, prefix):
    assert (await press(f"{prefix}_диван"))["keywords"] == []


async def test_channel_buttons(press):
    assert (await press("ch_toggle_chan_a"))["channels"] == ["chan_a"]
    assert (await press("ch_toggle_chan_a"))["channels"] == []
    assert (await press("ch_select_all"))["channels"] == ["chan_a", "chan_b"]
    assert (await press("ch_clear_all"))["channels"] == []
