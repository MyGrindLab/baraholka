"""KAN-57: classification output is validated and no batch is lost or doubled."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.infrastructure.mongo import MongoDBRepository
from src.services import chatgpt, monitor
from src.services.monitor import ChannelMonitor

VALID = {"Транспорт": ["Велосипеды и самокаты"]}


def reply(content: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=2),
    )


@pytest.fixture
def openai(monkeypatch) -> AsyncMock:
    """Mocked OpenAI `chat.completions.create`."""
    create = AsyncMock(return_value=reply(json.dumps(VALID)))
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
        (json.dumps(VALID), VALID),
        (f"```json\n{json.dumps(VALID)}\n```", VALID),
        (f"```\n{json.dumps(VALID)}\n```", VALID),
        ("not json", {}),
        ("[]", {}),
        ("null", {}),
        (None, {}),
        ('{"categories": [], "subcategories": []}', {}),
        (json.dumps(VALID | {"Выдумка": ["x"]}), VALID),
        ('{"Транспорт": ["Велосипеды и самокаты", "Выдумка"]}', VALID),
        ('{"Транспорт": "Велосипеды и самокаты"}', {"Транспорт": []}),
    ],
)
async def test_classify_ad_returns_only_known_categories(openai, content, expected):
    openai.return_value = reply(content)
    assert await chatgpt.classify_ad("text", []) == (expected, 3, 2)


async def test_classify_ad_requests_json_mode(openai):
    await chatgpt.classify_ad("text", [])
    kwargs = openai.await_args.kwargs
    assert kwargs["response_format"] == {"type": "json_object"}
    # OpenAI rejects json_object requests whose prompt never says "JSON".
    assert "JSON" in kwargs["messages"][0]["content"]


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


async def test_failed_call_does_not_stop_the_batch(db, channel_monitor, openai):
    ok = reply(json.dumps(VALID))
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


async def test_interrupted_run_keeps_finished_items_and_resumes_after_them(
    db, channel_monitor, openai, notify
):
    class Cancelled(BaseException):
        """Stands in for the CancelledError raised by the 5 minute run timeout."""

    openai.side_effect = [reply(json.dumps(VALID)), Cancelled()]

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
