"""KAN-57: classification output is validated and no batch is lost or doubled."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.core.categories import CATEGORIES
from src.infrastructure.mongo import MongoDBRepository
from src.services import chatgpt, monitor
from src.services.monitor import ChannelMonitor

VALID = {"Транспорт": ["Велосипеды и самокаты"]}


def categories(classifications: dict) -> str:
    """The model's reply for these classifications."""
    items = [
        {"category": category, "subcategories": subcategories}
        for category, subcategories in classifications.items()
    ]
    return json.dumps({"categories": items})


def reply(content: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=2),
    )


@pytest.fixture
def openai(monkeypatch) -> AsyncMock:
    """Mocked OpenAI `chat.completions.create`."""
    create = AsyncMock(return_value=reply(categories(VALID)))
    chat = SimpleNamespace(completions=SimpleNamespace(create=create))
    monkeypatch.setattr(chatgpt, "client", SimpleNamespace(chat=chat))
    return create


@pytest.fixture
def notify(monkeypatch) -> AsyncMock:
    mock = AsyncMock()
    monkeypatch.setattr(
        monitor,
        "NotificationService",
        lambda: SimpleNamespace(notify_new_items_batch=mock),
    )
    return mock


@pytest.fixture
def channel_monitor(db, openai, notify, monkeypatch) -> ChannelMonitor:
    monkeypatch.setattr(monitor.asyncio, "sleep", AsyncMock())
    # Translation has its own tests; here only classification uses OpenAI.
    monkeypatch.setattr(monitor, "translate_text", AsyncMock(return_value="перевод"))
    instance = ChannelMonitor()
    instance.mongo = MongoDBRepository(db)
    return instance


def message(message_id: int, **extra) -> SimpleNamespace:
    fields = {
        "id": message_id,
        "text": f"ad {message_id}",
        "peer_id": SimpleNamespace(channel_id=1),
        "reply_to_msg_id": None,
        "media": None,
        "grouped_id": None,
        "date": datetime(2025, 1, 1, tzinfo=UTC),
    }
    return SimpleNamespace(**(fields | extra))


async def run(channel_monitor: ChannelMonitor, messages: list) -> None:
    channel_monitor._fetch_batch = AsyncMock(  # type: ignore[method-assign]
        return_value=messages
    )
    await channel_monitor._process_messages(SimpleNamespace(username="chan"))


async def saved(db) -> dict[int, dict]:
    return {d["message_id"]: d for d in await db["chan"].find({}).to_list(None)}


def notified_ids(notify: AsyncMock) -> list[int]:
    return [i["message_id"] for c in notify.await_args_list for i in c.args[0]]


# ---- AC1: model output -----------------------------------------------------


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (categories(VALID), VALID),
        (f"```json\n{categories(VALID)}\n```", VALID),
        (f"```\n{categories(VALID)}\n```", VALID),
        ("not json", {}),
        ("[]", {}),
        ("null", {}),
        (None, {}),
        (categories({}), {}),
        ('{"categories": ["Транспорт", {}, {"category": []}]}', {}),
        (categories(VALID | {"Выдумка": ["x"]}), VALID),
        (categories({"Транспорт": ["Велосипеды и самокаты", "Выдумка"]}), VALID),
        (categories({"Транспорт": "Велосипеды и самокаты"}), {"Транспорт": []}),
    ],
)
async def test_classify_ad_returns_only_known_categories(openai, content, expected):
    openai.return_value = reply(content)
    assert await chatgpt.classify_ad("text", []) == (expected, 3, 2)


async def test_classify_ad_allows_only_real_categories(openai):
    await chatgpt.classify_ad("text", [])
    kwargs = openai.await_args.kwargs
    assert kwargs["extra_body"] == {"reasoning_effort": "none"}

    json_schema = kwargs["response_format"]["json_schema"]
    assert json_schema["strict"] is True
    options = json_schema["schema"]["properties"]["categories"]["items"]["anyOf"]
    allowed = {
        option["properties"]["category"]["enum"][0]: option["properties"][
            "subcategories"
        ]["items"]["enum"]
        for option in options
    }
    assert allowed == CATEGORIES


# ---- AC2: exactly once -----------------------------------------------------


async def test_non_grouped_message_is_processed_once(
    db, channel_monitor, openai, notify
):
    await run(channel_monitor, [message(1)])
    assert openai.await_count == 1
    assert notified_ids(notify) == [1]
    assert (await saved(db))[1]["classifications"] == VALID


async def test_album_is_one_item_and_skipped_when_already_saved(
    db, channel_monitor, openai, notify
):
    album = [message(1, grouped_id=7), message(2, grouped_id=7)]
    await run(channel_monitor, album)
    await run(channel_monitor, album[1:])
    assert openai.await_count == 1
    assert notified_ids(notify) == [1]
    assert list(await saved(db)) == [1]


# ---- AC3: one failure doesn't lose the batch -------------------------------


async def test_failed_call_does_not_stop_the_batch(db, channel_monitor, openai, notify):
    ok = reply(categories(VALID))
    openai.side_effect = [ok, TimeoutError("openai"), ok]

    await run(
        channel_monitor,
        [message(1), message(2), message(3), message(4, reply_to_msg_id=1)],
    )

    docs = await saved(db)
    assert sorted(docs) == [1, 2, 3, 4]
    assert docs[2]["classifications"] == {}
    assert docs[2]["classification_status"] == "failed"
    assert docs[3]["classifications"] == VALID
    assert "classification_status" not in docs[3]
    assert notified_ids(notify) == [1, 3]


async def test_interrupted_run_keeps_finished_items_and_resumes_after_them(
    db, channel_monitor, openai, notify
):
    class Cancelled(BaseException):
        """Stands in for the CancelledError raised by the 5 minute run timeout."""

    openai.side_effect = [reply(categories(VALID)), Cancelled()]

    # The reply (3) is newer than the ad being classified (2): saving it early
    # would make the next run skip ad 2.
    with pytest.raises(Cancelled):
        await run(
            channel_monitor, [message(1), message(2), message(3, reply_to_msg_id=1)]
        )

    assert list(await saved(db)) == [1]
    assert notified_ids(notify) == [1]
    assert await channel_monitor.mongo.get_last_message_id("chan") == 1


async def test_notification_error_does_not_stop_the_batch(db, channel_monitor, notify):
    notify.side_effect = RuntimeError("telegram")
    await run(channel_monitor, [message(1), message(2)])
    assert sorted(await saved(db)) == [1, 2]


# ---- retrying failed ads ---------------------------------------------------


@pytest.fixture
def telegram(channel_monitor, monkeypatch) -> AsyncMock:
    """Telegram client that returns each requested message, with an image."""

    async def get_messages(_channel, ids):
        return [
            message(i, media=SimpleNamespace(), grouped_id=7 if len(ids) > 1 else None)
            for i in ids
        ]

    async def download_media(_media, file):
        file.write(b"raw")

    client = AsyncMock()
    client.get_messages.side_effect = get_messages
    client.download_media.side_effect = download_media
    channel_monitor._telegram_client = client
    monkeypatch.setattr(
        ChannelMonitor, "compress_and_resize_image", staticmethod(lambda _: b"img")
    )
    return client


async def add_failed(db, message_id: int, hours_ago: float = 1, **extra) -> None:
    doc = {
        "message_id": message_id,
        "submessage_ids": [],
        "posted_at": datetime.now(UTC) - timedelta(hours=hours_ago),
        "text": f"ad {message_id}",
        "classifications": {},
        "classification_status": "failed",
    }
    await db["chan"].insert_one(doc | extra)


async def test_failed_ad_is_classified_and_announced_once_on_a_later_run(
    db, channel_monitor, openai, notify, telegram
):
    await add_failed(db, 1, submessage_ids=[2], classification_attempts=3)

    await run(channel_monitor, [])
    await run(channel_monitor, [])

    doc = (await saved(db))[1]
    assert doc["classifications"] == VALID
    assert "classification_status" not in doc
    assert "classification_attempts" not in doc
    assert openai.await_count == 1
    assert notified_ids(notify) == [1]
    # The text plus both album images, fetched again from Telegram.
    assert len(openai.await_args.kwargs["messages"][1]["content"]) == 3


async def test_deleted_message_is_retried_with_its_text_only(
    db, channel_monitor, openai, telegram
):
    telegram.get_messages.side_effect = None
    telegram.get_messages.return_value = [None]
    await add_failed(db, 1)

    await run(channel_monitor, [])

    assert (await saved(db))[1]["classifications"] == VALID
    assert len(openai.await_args.kwargs["messages"][1]["content"]) == 1


async def test_retries_stop_at_the_first_failure_and_rotate(
    db, channel_monitor, openai, notify, telegram
):
    await add_failed(db, 1)
    await add_failed(db, 2)
    ok = reply(categories(VALID))
    openai.side_effect = [TimeoutError("openai"), ok, TimeoutError("openai")]

    await run(channel_monitor, [])
    assert openai.await_count == 1

    # Ad 1 failed last time, so ad 2 goes first now.
    await run(channel_monitor, [])
    docs = await saved(db)
    assert docs[2]["classifications"] == VALID
    assert docs[1]["classification_status"] == "failed"
    assert docs[1]["classification_attempts"] == 2
    assert notified_ids(notify) == [2]


async def test_failed_retry_does_not_hold_up_new_messages(
    db, channel_monitor, openai, telegram
):
    await add_failed(db, 1)
    openai.side_effect = [TimeoutError("openai"), reply(categories(VALID))]

    await run(channel_monitor, [message(2)])

    assert (await saved(db))[2]["classifications"] == VALID


async def test_old_failures_are_left_alone(db, channel_monitor, openai, telegram):
    await add_failed(db, 1, hours_ago=25)
    await run(channel_monitor, [])
    openai.assert_not_awaited()
