"""English interface for the bot and the API, and English translations of ads."""

import asyncio
import json
import string
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from telegram import Message

from src.core.categories import CATEGORIES, CATEGORY_NAMES_EN
from src.core.i18n import LANGUAGES, TEXTS, detect_language, text_language
from src.core.settings import settings
from src.infrastructure.mongo import MongoDBRepository
from src.services import chatgpt
from src.services.monitor import ChannelMonitor
from src.services.notifications import MAX_TRANSLATION_LENGTH, NotificationService
from src.services.translations import get_translation
from src.tg.bot import SubscriptionBot, get_main_menu_keyboard

SOFA = {"Мебель": ["Диваны и кресла"]}
CONTEXT: Any = SimpleNamespace(user_data={})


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


@pytest.fixture
def openai(monkeypatch) -> AsyncMock:
    """Mocked OpenAI: classifies requests with a schema, translates the others."""

    async def create(**kwargs):
        system = kwargs["messages"][0]["content"]
        if "response_format" in kwargs:
            content = json.dumps(
                {
                    "categories": [
                        {"category": category, "subcategories": subcategories}
                        for category, subcategories in SOFA.items()
                    ]
                }
            )
        else:
            content = (
                "Selling a sofa" if "into natural English" in system else "Продам диван"
            )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=3, completion_tokens=2),
        )

    mock = AsyncMock(side_effect=create)
    chat = SimpleNamespace(completions=SimpleNamespace(create=mock))
    monkeypatch.setattr(chatgpt, "client", SimpleNamespace(chat=chat))
    return mock


async def add_user(db, user_id: int = 1, **extra) -> None:
    user = {"user_id": user_id, "subscriptions": {}, "keywords": [], "channels": []}
    await db.users.insert_one(user | extra)


def text_update(text: str = "", language_code: str = "ru") -> Any:
    user = SimpleNamespace(
        id=1, username="u", first_name="A<b", language_code=language_code
    )
    return SimpleNamespace(
        effective_user=user,
        message=SimpleNamespace(text=text, reply_text=AsyncMock()),
        callback_query=None,
    )


# ---- texts -----------------------------------------------------------------


def test_every_category_has_an_english_name():
    names = set(CATEGORIES) | {sub for subs in CATEGORIES.values() for sub in subs}
    assert set(CATEGORY_NAMES_EN) == names


@pytest.mark.parametrize("key", TEXTS)
def test_texts_exist_in_every_language_with_the_same_placeholders(key):
    def fields(text: str) -> set:
        return {name for _, name, _, _ in string.Formatter().parse(text) if name}

    assert set(TEXTS[key]) == set(LANGUAGES)
    assert fields(TEXTS[key]["ru"]) == fields(TEXTS[key]["en"])


@pytest.mark.parametrize(
    ("code", "language"),
    [("ru", "ru"), ("uk", "ru"), ("en", "en"), ("en-US", "en"), ("de", "en")],
)
def test_detect_language(code, language):
    assert detect_language(code) == language


def test_category_names_endpoint(client):
    assert client.get("/api/category-names").json() == CATEGORY_NAMES_EN


# ---- bot -------------------------------------------------------------------


async def test_new_user_gets_their_telegram_language(db, bot):
    update = text_update(language_code="en")
    await bot.start(update, CONTEXT)

    assert update.message.reply_text.await_args.args[0].startswith("👋 Hi, A&lt;b!")
    assert (await db.users.find_one({"user_id": 1}))["language"] == "en"


async def test_existing_user_without_a_language_stays_russian(db, bot):
    await add_user(db)
    update = text_update(language_code="en")
    await bot.start(update, CONTEXT)
    assert "Привет" in update.message.reply_text.await_args.args[0]


async def test_language_button_switches_language_and_menu(db, bot):
    await add_user(db)
    query = SimpleNamespace(
        data="lang_en",
        answer=AsyncMock(),
        edit_message_text=AsyncMock(),
        message=AsyncMock(spec=Message),
    )
    update: Any = SimpleNamespace(
        effective_user=SimpleNamespace(id=1), message=None, callback_query=query
    )
    await bot.handle_callback(update, CONTEXT)

    assert (await db.users.find_one({"user_id": 1}))["language"] == "en"
    markup = query.message.reply_text.await_args.kwargs["reply_markup"]
    assert markup == get_main_menu_keyboard("en")


@pytest.mark.parametrize("label", ["🔔 Подписаться", "🔔 Subscribe"])
async def test_menu_buttons_work_in_both_languages(db, bot, label):
    await add_user(db, language="en")
    update = text_update(label)
    await bot.handle_message(update, CONTEXT)

    call = update.message.reply_text.await_args
    assert "Choose categories" in call.args[0]
    labels = [row[0].text for row in call.kwargs["reply_markup"].inline_keyboard]
    assert "⬜ Real estate" in labels


# ---- notifications ---------------------------------------------------------


def ad(**extra) -> dict:
    return {
        "message_id": 5,
        "text": "Продам диван",
        "tg_link": "https://t.me/c/123/5",
        "channel_name": "chan",
        "classifications": SOFA,
    } | extra


def sent(service) -> dict[int, str]:
    return {
        c.kwargs["chat_id"]: c.kwargs["text"]
        for c in service.bot.send_message.await_args_list
    }


async def test_category_alert_is_in_the_readers_language(db, service):
    await add_user(db, 1, subscriptions=SOFA)
    await add_user(db, 2, subscriptions=SOFA, language="en")
    await service.notify_new_items_batch([ad()])

    texts = sent(service)
    assert "Диваны и кресла" in texts[1]
    assert "Sofas and armchairs" in texts[2]


# ---- translating ads -------------------------------------------------------


def buttons(service) -> dict[int, list[str]]:
    return {
        c.kwargs["chat_id"]: [
            b.callback_data
            for row in c.kwargs["reply_markup"].inline_keyboard
            for b in row
        ]
        for c in service.bot.send_message.await_args_list
    }


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("Продам диван", "ru"),
        ("Selling a sofa", "en"),
        ("iPhone 15 Pro Max 256GB продам", "ru"),
        ("Диван https://example.com/some/very/long/link @some_username", "ru"),
        ("Selling my sofa, pickup from Dubai Marina today, ask for Аня", "en"),
        ("+971 50 000 0000 🛋", None),
        ("https://example.com @user", None),
        ("", None),
        (None, None),
    ],
)
def test_text_language(text, language):
    assert text_language(text) == language


@pytest.mark.parametrize(
    ("text", "direction"),
    [
        ("Диван", "from Russian into natural English"),
        ("Sofa", "from English into natural Russian"),
    ],
)
async def test_ads_are_translated_into_the_other_language(openai, text, direction):
    await chatgpt.translate_ad(text)
    system, user = openai.await_args.kwargs["messages"]
    assert direction in system["content"]
    assert user["content"] == text
    assert openai.await_args.kwargs["model"] == settings.openai_translation_model
    assert openai.await_args.kwargs["extra_body"] == {"reasoning_effort": "none"}


async def test_translate_button_is_for_readers_of_the_other_language(db, service):
    await add_user(db, 1, subscriptions=SOFA)
    await add_user(db, 2, subscriptions=SOFA, language="en")

    await service.notify_new_items_batch([ad()])
    sent_buttons = buttons(service)
    assert "tl_5_chan" not in sent_buttons[1]
    assert sent_buttons[2][0] == "tl_5_chan"

    await service.notify_new_items_batch([ad(text="Selling a sofa")])
    sent_buttons = buttons(service)
    assert sent_buttons[1][0] == "tl_5_chan"
    assert "tl_5_chan" not in sent_buttons[2]


async def press_translate(bot, data: str) -> Any:
    message = AsyncMock(spec=Message)
    query = SimpleNamespace(data=data, answer=AsyncMock(), message=message)
    update: Any = SimpleNamespace(
        effective_user=SimpleNamespace(id=1), message=None, callback_query=query
    )
    await bot.handle_callback(update, CONTEXT)
    return message.reply_text


async def test_translate_button_replies_and_pays_once(db, bot, openai):
    await add_user(db, language="en")
    await db["channels"].insert_one({"name": "my_chan"})
    await db["my_chan"].insert_one(ad())

    for _ in range(2):
        reply = await press_translate(bot, "tl_5_my_chan")
        assert "Selling a sofa" in reply.await_args.args[0]

    assert openai.await_count == 1


@pytest.mark.parametrize("data", ["tl_5_users", "tl_99_chan", "tl_x"])
async def test_translate_button_for_a_missing_ad(db, bot, openai, data):
    await add_user(db, language="en")
    await db["channels"].insert_one({"name": "chan"})
    reply = await press_translate(bot, data)
    assert "Couldn't translate" in reply.await_args.args[0]
    openai.assert_not_awaited()


async def test_simultaneous_requests_share_one_translation(db, openai):
    await db["chan"].insert_one(ad())
    results = await asyncio.gather(
        *(get_translation(db, "chan", 5) for _ in range(5)),
    )
    assert results == ["Selling a sofa"] * 5
    assert openai.await_count == 1


def set_text(seeded_db, text: str) -> None:
    asyncio.run(
        seeded_db["chan_a"].update_one({"message_id": 1}, {"$set": {"text": text}})
    )


@pytest.mark.parametrize(
    ("text", "language", "translation"),
    [("Диван", "ru", "Selling a sofa"), ("Sofa", "en", "Продам диван")],
)
def test_translation_endpoint_translates_once_and_saves(
    seeded_db, client, openai, text, language, translation
):
    set_text(seeded_db, text)
    assert client.get("/api/chan_a/1").json()["text_language"] == language

    for _ in range(2):
        resp = client.post("/api/chan_a/1/translation")
        assert resp.json() == {"text": translation}

    assert openai.await_count == 1


# Message 4 is a reply: only ads in the feed can be translated.
@pytest.mark.parametrize("path", ["users/1", "chan_a/99", "chan_a/4"])
def test_translation_of_an_unknown_ad_is_404(client, openai, path):
    assert client.post(f"/api/{path}/translation").status_code == 404
    openai.assert_not_awaited()


def test_ad_without_words_is_404_and_costs_nothing(seeded_db, client, openai):
    set_text(seeded_db, "🛋 200")
    assert client.post("/api/chan_a/1/translation").status_code == 404
    openai.assert_not_awaited()


def test_paid_translations_on_request_are_limited(
    seeded_db, client, openai, monkeypatch
):
    monkeypatch.setattr(settings, "on_demand_translations_per_day", 1)
    assert client.post("/api/chan_a/1/translation").status_code == 200
    assert client.post("/api/chan_a/2/translation").status_code == 429
    # Saved translations stay available.
    assert client.post("/api/chan_a/1/translation").status_code == 200
    assert openai.await_count == 1


async def test_translate_button_past_the_limit(db, bot, openai, monkeypatch):
    monkeypatch.setattr(settings, "on_demand_translations_per_day", 0)
    await add_user(db, language="en")
    await db["channels"].insert_one({"name": "chan"})
    await db["chan"].insert_one(ad())
    reply = await press_translate(bot, "tl_5_chan")
    assert "Couldn't translate" in reply.await_args.args[0]
    openai.assert_not_awaited()


async def test_new_ads_are_translated_when_readers_hit_the_limit(
    db, channel_monitor, openai, monkeypatch
):
    monkeypatch.setattr(settings, "on_demand_translations_per_day", 0)
    await ingest(channel_monitor, "Диван")
    assert (await db["chan"].find_one({}))["text_en"] == "Selling a sofa"


def test_failed_translation_is_502_and_can_be_retried(seeded_db, client, openai):
    working = openai.side_effect
    openai.side_effect = TimeoutError
    assert client.post("/api/chan_a/1/translation").status_code == 502
    openai.side_effect = working
    assert client.post("/api/chan_a/1/translation").status_code == 200


# ---- translating new ads -------------------------------------------------


@pytest.fixture
def notify(monkeypatch) -> AsyncMock:
    mock = AsyncMock()
    monkeypatch.setattr(ChannelMonitor, "_notify", mock)
    return mock


@pytest.fixture
def channel_monitor(db, notify, monkeypatch) -> ChannelMonitor:
    monkeypatch.setattr("src.services.monitor.asyncio.sleep", AsyncMock())
    instance = ChannelMonitor()
    instance.mongo = MongoDBRepository(db)
    instance._telegram_client = AsyncMock()
    return instance


async def ingest(channel_monitor: Any, *texts: str) -> None:
    channel_monitor._fetch_batch = AsyncMock(
        return_value=[
            SimpleNamespace(
                id=message_id,
                text=text,
                peer_id=SimpleNamespace(channel_id=1),
                reply_to_msg_id=None,
                media=None,
                grouped_id=None,
                date=datetime(2025, 1, 1, tzinfo=UTC),
            )
            for message_id, text in enumerate(texts, start=1)
        ]
    )
    await channel_monitor._process_messages(SimpleNamespace(username="chan"))


async def test_new_ads_are_saved_and_announced_with_a_translation(
    db, channel_monitor, notify, openai
):
    await ingest(channel_monitor, "Диван", "Sofa")

    docs = {d["message_id"]: d for d in await db["chan"].find({}).to_list(None)}
    assert docs[1]["text_en"] == "Selling a sofa" and "text_ru" not in docs[1]
    assert docs[2]["text_ru"] == "Продам диван" and "text_en" not in docs[2]

    announced = {c.args[0]["message_id"]: c.args[0] for c in notify.await_args_list}
    assert announced[1]["text_en"] == "Selling a sofa"
    assert announced[2]["text_ru"] == "Продам диван"


async def test_reposted_ad_is_translated_once(db, channel_monitor, openai):
    await ingest(channel_monitor, "Диван", "Стол", "Диван ")

    translations = [
        c for c in openai.await_args_list if "response_format" not in c.kwargs
    ]
    assert len(translations) == 2
    assert await db["chan"].count_documents({"text_en": "Selling a sofa"}) == 3


async def test_failed_translation_does_not_stop_the_alert(
    db, channel_monitor, notify, openai, monkeypatch
):
    monkeypatch.setattr(
        "src.services.translations.translate_ad", AsyncMock(side_effect=TimeoutError)
    )
    await ingest(channel_monitor, "Диван")

    doc = await db["chan"].find_one({})
    assert doc["classifications"] == SOFA
    assert "text_en" not in doc and "classification_status" not in doc
    notify.assert_awaited_once()


async def test_hidden_ads_are_not_translated(db, channel_monitor, monkeypatch):
    translate = AsyncMock()
    monkeypatch.setattr("src.services.translations.translate_ad", translate)
    monkeypatch.setattr(
        "src.services.monitor.classify_ad", AsyncMock(return_value=({}, 0, 0))
    )
    await ingest(channel_monitor, "Спам")
    translate.assert_not_awaited()


async def test_retried_ad_is_translated(db, channel_monitor, notify, openai):
    await db["chan"].insert_one(
        {
            "message_id": 1,
            "submessage_ids": [],
            "posted_at": datetime.now(UTC),
            "text": "Диван",
            "classifications": {},
            "classification_status": "failed",
        }
    )
    channel_monitor._telegram_client.get_messages.return_value = [None]
    await ingest(channel_monitor)

    assert (await db["chan"].find_one({}))["text_en"] == "Selling a sofa"
    assert notify.await_args.args[0]["text_en"] == "Selling a sofa"


async def test_alert_includes_the_translation_instead_of_a_button(db, service):
    await add_user(db, 1, subscriptions=SOFA)
    await add_user(db, 2, subscriptions=SOFA, language="en")
    await service.notify_new_items_batch([ad(text_en="A <sofa>" + "x" * 4000)])

    texts = sent(service)
    assert "sofa" not in texts[1]
    assert "A &lt;sofa&gt;" in texts[2] and "…" in texts[2]
    assert len(texts[2]) < MAX_TRANSLATION_LENGTH + 500
    assert "tl_5_chan" not in buttons(service)[2]


async def test_keywords_match_the_translation_into_the_users_language(db, service):
    await add_user(db, 1, keywords=["sofa"])
    await add_user(db, 2, keywords=["sofa"], language="en")
    await add_user(db, 3, keywords=["диван"], language="en")
    await service.notify_new_items_batch([ad(classifications={}, text_en="A sofa")])
    assert set(sent(service)) == {2, 3}


async def test_russian_keyword_finds_an_english_ad(db, service):
    await add_user(db, 1, keywords=["диван"])
    english_ad = ad(text="Selling a sofa", text_ru="Продам диван")
    await service.notify_new_items_batch([english_ad])
    assert "Продам диван" in sent(service)[1]


@pytest.mark.parametrize(
    ("text", "translation"),
    [
        ("Диван", {"text_en": "Leather couch"}),
        ("Leather couch", {"text_ru": "Диван"}),
    ],
)
def test_search_finds_the_translation(seeded_db, client, text, translation):
    asyncio.run(
        seeded_db["chan_b"].update_one(
            {"message_id": 10}, {"$set": {"text": text} | translation}
        )
    )
    for search in ("COUCH", "диван"):
        resp = client.get("/api/items", params={"channel": "chan_b", "search": search})
        assert resp.json()["total"] == 1
