"""KAN-64: keyword buttons, matching, channel filter, escaping and deduplication."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telegram import Message

from src.core.keywords import find_keyword, keyword_id
from src.infrastructure.mongo import MongoDBRepository
from src.services.notifications import NotificationService
from src.tg.bot import SubscriptionBot

LONG_KEYWORD = "двухкомнатная квартира в дубай марина 12"
TELEGRAM_CALLBACK_LIMIT = 64


@pytest.fixture
def bot(db) -> SubscriptionBot:
    instance = SubscriptionBot.__new__(SubscriptionBot)
    instance.mongo = MongoDBRepository(db)
    instance.application = None
    return instance


@pytest.fixture
def service(db, monkeypatch) -> NotificationService:
    instance = NotificationService.__new__(NotificationService)
    instance.bot = AsyncMock()
    instance.mongo = MongoDBRepository(db)
    monkeypatch.setattr("src.services.notifications.asyncio.sleep", AsyncMock())
    return instance


async def add_user(db, user_id: int = 1, **extra) -> None:
    user = {"user_id": user_id, "subscriptions": {}, "keywords": [], "channels": []}
    await db.users.insert_one(user | extra)


def text_update(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=1),
        message=SimpleNamespace(text=text, reply_text=AsyncMock()),
        callback_query=None,
    )


def button_update(data: str) -> SimpleNamespace:
    query = SimpleNamespace(
        data=data, answer=AsyncMock(), edit_message_text=AsyncMock(), message=None
    )
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=1), message=None, callback_query=query
    )


def callback_data(markup) -> list[str]:
    return [button.callback_data for row in markup.inline_keyboard for button in row]


async def send_keyword(bot, text: str) -> SimpleNamespace:
    update = text_update(text)
    context = SimpleNamespace(user_data={"awaiting_keyword": True})
    await bot.handle_message(update, context)
    return update


# ---- AC1: long keywords ----------------------------------------------------


async def test_long_cyrillic_keyword_is_added_listed_and_removed(db, bot):
    assert len(LONG_KEYWORD) == 40
    await add_user(db)

    await send_keyword(bot, LONG_KEYWORD)
    assert await bot.mongo.get_user_keywords(1) == [LONG_KEYWORD]

    update = text_update("🔑 Ключевые слова")
    await bot.manage_keywords(update, SimpleNamespace())
    data = callback_data(update.message.reply_text.await_args.kwargs["reply_markup"])
    assert all(len(d.encode()) <= TELEGRAM_CALLBACK_LIMIT for d in data)

    await bot.handle_callback(button_update(data[0]), SimpleNamespace())
    assert await bot.mongo.get_user_keywords(1) == []


async def test_long_keyword_can_be_removed_from_a_notification(db, bot, service):
    await add_user(db, keywords=[LONG_KEYWORD, "диван"])
    (data,) = callback_data(
        service._create_keyword_unsubscribe_keyboard([LONG_KEYWORD])
    )
    assert len(data.encode()) <= TELEGRAM_CALLBACK_LIMIT

    await bot.handle_callback(button_update(data), SimpleNamespace())
    assert await bot.mongo.get_user_keywords(1) == ["диван"]


async def test_used_notification_button_says_so(db, bot):
    await add_user(db, keywords=["диван"])
    update = button_update(f"kw_notif_{keyword_id('iphone')}")
    update.callback_query.message = AsyncMock(spec=Message)

    await bot.handle_callback(update, SimpleNamespace())

    update.callback_query.answer.assert_awaited_once()
    (text,) = update.callback_query.message.reply_text.await_args.args
    assert "уже отписались" in text
    assert await bot.mongo.get_user_keywords(1) == ["диван"]


def test_find_keyword_resolves_ids_and_older_raw_buttons():
    keywords = ["iphone", LONG_KEYWORD]
    assert find_keyword(keyword_id("iphone"), keywords) == "iphone"
    assert find_keyword("iphone", keywords) == "iphone"
    assert find_keyword(LONG_KEYWORD[:30], keywords) == LONG_KEYWORD
    assert find_keyword("iph", keywords) is None
    assert find_keyword(keyword_id("removed"), keywords) is None


@pytest.mark.parametrize("text", ["a", "!!!", "🚗", "x" * 51])
async def test_unusable_keyword_is_rejected(db, bot, text):
    await add_user(db)
    await send_keyword(bot, text)
    assert await bot.mongo.get_user_keywords(1) == []


# ---- AC2: channel filter and link ------------------------------------------


async def test_keyword_alert_respects_channels_and_links_to_the_right_one(db, service):
    await add_user(db, 1, keywords=["диван"], channels=["chan_a"])
    await add_user(db, 2, keywords=["диван"], channels=["chan_b"])
    await add_user(db, 3, keywords=["диван"])

    await service.notify_new_items_batch(
        [
            {
                "message_id": 5,
                "text": "Продам диван",
                "tg_link": "https://t.me/c/123/5",
                "channel_name": "chan_b",
            }
        ]
    )

    sent = {
        c.kwargs["chat_id"]: c.kwargs["text"]
        for c in service.bot.send_message.await_args_list
    }
    assert set(sent) == {2, 3}
    assert all("https://t.me/chan_b/5" in text for text in sent.values())


# ---- one alert per user and ad ---------------------------------------------

ITEM = {
    "message_id": 5,
    "text": "Продам диван",
    "tg_link": "https://t.me/c/123/5",
    "channel_name": "chan",
    "classifications": {"Мебель": ["Диваны и кресла"]},
}


async def test_user_matching_category_and_keyword_gets_one_alert(db, service):
    await add_user(
        db, subscriptions={"Мебель": ["Диваны и кресла"]}, keywords=["диван"]
    )
    await service.notify_new_items_batch([ITEM])
    assert service.bot.send_message.await_count == 1


# ---- matching --------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "keyword", "matches"),
    [
        ("Продам диван, недорого", "диван", True),
        ("Продаю (квартиру).", "квартира", True),
        ("iPhone15 новый", "iphone", True),
        ("Продам IPHONE 15 Pro", "iphone 15", True),
        ("15 iphone", "iphone 15", False),
        ("который час", "кот", False),
        ("скот", "кот", False),
        ("отдам кота", "кот", False),
        ("рыжий кот!", "кот", True),
        ("wi-fi роутер", "wi-fi", True),
        ("", "диван", False),
        ("что угодно", "!!!", False),
    ],
)
def test_match_keywords(service, text, keyword, matches):
    assert service._match_keywords(text, [keyword]) == ([keyword] if matches else [])


# ---- HTML escaping ---------------------------------------------------------


def test_notification_text_is_escaped(service):
    multi = service._format_notification_multi([("A<b", "C&D")], "", "ch<an")
    assert "A&lt;b" in multi and "C&amp;D" in multi and "ch&lt;an" in multi
    assert "x&lt;y" in service._format_notification("x<y", "", "")


async def test_keyword_lists_are_escaped(db, bot):
    await add_user(db)
    update = await send_keyword(bot, "a<b & c")
    sent = [c.args[0] for c in update.message.reply_text.await_args_list]
    assert len(sent) == 2
    assert all("a&lt;b &amp; c" in text and "a<b" not in text for text in sent)
