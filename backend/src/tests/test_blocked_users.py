"""KAN-70: users who blocked the bot are skipped and un-blocked on activity."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telegram.error import (
    BadRequest,
    Forbidden,
    NetworkError,
    RetryAfter,
    TelegramError,
    TimedOut,
)

from src.infrastructure.mongo import MongoDBRepository
from src.services.notifications import NotificationService
from src.tg.bot import SubscriptionBot

NOW = datetime(2025, 1, 1, tzinfo=UTC)


@pytest.fixture
def repo(db) -> MongoDBRepository:
    return MongoDBRepository(db)


@pytest.fixture
def service(db, repo, monkeypatch):
    """NotificationService without a real Bot; bot and mongo are test doubles."""
    svc = NotificationService.__new__(NotificationService)
    svc.bot = AsyncMock()
    svc.mongo = repo

    async def no_sleep(_):
        return None

    monkeypatch.setattr("src.services.notifications.asyncio.sleep", no_sleep)
    return svc


@pytest.fixture
def bot(repo):
    b = SubscriptionBot.__new__(SubscriptionBot)
    b.mongo = repo
    b.application = None
    return b


async def add_user(db, user_id: int, **extra) -> None:
    await db.users.insert_one(
        {
            "user_id": user_id,
            "subscriptions": {},
            "keywords": [],
            "channels": [],
            **extra,
        }
    )


async def get_user(db, user_id: int) -> dict:
    return await db.users.find_one({"user_id": user_id})


def ids(users: list[dict]) -> set[int]:
    return {u["user_id"] for u in users}


def sent_to(service) -> set[int]:
    return {c.kwargs["chat_id"] for c in service.bot.send_message.await_args_list}


# ---- (a)(b)(c) send_notification -------------------------------------------


@pytest.mark.parametrize(
    "message",
    ["Forbidden: bot was blocked by the user", "Forbidden: user is deactivated"],
)
async def test_forbidden_marks_user_blocked_and_returns_false(db, service, message):
    await add_user(db, 1)
    service.bot.send_message.side_effect = Forbidden(message)

    assert await service.send_notification(1, "hi") is False

    user = await get_user(db, 1)
    assert user["blocked_at"] is not None
    assert user.get("blocked_reason")


@pytest.mark.parametrize(
    "error",
    [
        NetworkError("net down"),
        TimedOut("timeout"),
        RetryAfter(5),
        BadRequest("chat not found"),
        TelegramError("other"),
    ],
    ids=lambda e: type(e).__name__,
)
async def test_transient_errors_do_not_mark_user(db, service, error):
    await add_user(db, 1)
    service.bot.send_message.side_effect = error

    assert await service.send_notification(1, "hi") is False

    user = await get_user(db, 1)
    assert user.get("blocked_at") is None
    assert "blocked_reason" not in user


async def test_successful_send_returns_true_and_does_not_mark(db, service):
    await add_user(db, 1)
    assert await service.send_notification(1, "hi") is True
    assert (await get_user(db, 1)).get("blocked_at") is None


# ---- repository helpers ----------------------------------------------------


async def test_mark_and_clear_user_blocked(db, repo):
    await add_user(db, 1, subscriptions={"electronics": ["phones"]}, keywords=["x"])

    await repo.mark_user_blocked(1, "bot was blocked")
    user = await get_user(db, 1)
    assert user["blocked_at"] is not None
    assert user["blocked_reason"] == "bot was blocked"

    await repo.clear_user_blocked(1)
    user = await get_user(db, 1)
    assert "blocked_at" not in user
    assert "blocked_reason" not in user
    assert user["subscriptions"] == {"electronics": ["phones"]}
    assert user["keywords"] == ["x"]


# ---- (d) recipient queries -------------------------------------------------


async def test_get_subscribers_for_item_excludes_blocked(db, repo):
    subs = {"electronics": ["phones"]}
    await add_user(db, 1, subscriptions=subs)  # field missing
    await add_user(db, 2, subscriptions=subs, blocked_at=None)  # explicit null
    await add_user(db, 3, subscriptions=subs, blocked_at=NOW, blocked_reason="r")

    result = await repo.get_subscribers_for_item("electronics", "phones")

    assert ids(result) == {1, 2}


async def test_get_all_keyword_subscribers_excludes_blocked(db, repo):
    await add_user(db, 1, keywords=["iphone"])  # field missing
    await add_user(db, 2, keywords=["iphone"], blocked_at=None)
    await add_user(db, 3, keywords=["iphone"], blocked_at=NOW, blocked_reason="r")
    await add_user(db, 4, keywords=[])  # no keywords, never returned

    result = await repo.get_all_keyword_subscribers()

    assert ids(result) == {1, 2}


# ---- (e) channel filter + blocked filter -----------------------------------


async def test_channel_filter_combined_with_blocked_filter(db, repo):
    subs = {"electronics": ["phones"]}
    await add_user(db, 1, subscriptions=subs, channels=[])  # all channels
    await add_user(db, 2, subscriptions=subs, channels=["chan_a"])
    await add_user(db, 3, subscriptions=subs, channels=["chan_b"])  # wrong channel
    await add_user(db, 4, subscriptions=subs, channels=["chan_a"], blocked_at=NOW)
    await add_user(db, 5, subscriptions=subs, channels=[], blocked_at=NOW)
    await db.users.insert_one({"user_id": 6, "subscriptions": subs})  # no channels key
    await db.users.insert_one(
        {"user_id": 7, "subscriptions": subs, "blocked_at": NOW}
    )  # no channels key, blocked

    result = await repo.get_subscribers_for_item("electronics", "phones", "chan_a")

    assert ids(result) == {1, 2, 6}


# ---- (f) end-to-end notification -------------------------------------------

ITEM = {
    "message_id": 1,
    "channel_name": "chan_a",
    "tg_link": "https://t.me/chan_a/1",
    "classifications": {"electronics": ["phones"]},
}


async def test_notify_new_item_skips_blocked_users(db, service):
    subs = {"electronics": ["phones"]}
    await add_user(db, 1, subscriptions=subs)
    await add_user(db, 2, subscriptions=subs, blocked_at=NOW, blocked_reason="r")
    await add_user(db, 3, subscriptions=subs, blocked_at=None)

    await service.notify_new_item(ITEM)

    assert sent_to(service) == {1, 3}


async def test_notify_keyword_subscribers_skips_blocked_users(db, service):
    await add_user(db, 1, keywords=["iphone"])
    await add_user(db, 2, keywords=["iphone"], blocked_at=NOW, blocked_reason="r")
    await add_user(db, 3, keywords=["iphone"], blocked_at=None)

    await service.notify_keyword_subscribers(
        {"message_id": 1, "text": "selling iphone 15", "tg_link": "https://t.me/c/1"}
    )

    assert sent_to(service) == {1, 3}


async def test_user_blocking_during_send_is_skipped_on_next_item(db, service):
    await add_user(db, 1, subscriptions={"electronics": ["phones"]})
    service.bot.send_message.side_effect = Forbidden("Forbidden: bot was blocked")

    await service.notify_new_item(ITEM)
    assert service.bot.send_message.await_count == 1

    await service.notify_new_item(ITEM)
    assert service.bot.send_message.await_count == 1  # no second attempt


# ---- (g) activity clears the flag ------------------------------------------


def make_update(user_id: int) -> SimpleNamespace:
    user = SimpleNamespace(id=user_id, username="u", first_name="U")
    return SimpleNamespace(
        effective_user=user,
        effective_chat=SimpleNamespace(id=user_id, type="private"),
    )


async def test_track_activity_clears_blocked_flag(db, bot):
    await add_user(db, 1, blocked_at=NOW, blocked_reason="r", keywords=["k"])

    await bot.track_activity(make_update(1), SimpleNamespace())

    user = await get_user(db, 1)
    assert "blocked_at" not in user
    assert "blocked_reason" not in user
    assert user["keywords"] == ["k"]


async def test_track_activity_without_user_is_noop(bot):
    update = SimpleNamespace(effective_user=None, effective_chat=None)
    await bot.track_activity(update, SimpleNamespace())


async def test_ensure_user_clears_blocked_and_keeps_data(db, repo):
    await add_user(
        db,
        1,
        subscriptions={"electronics": ["phones"]},
        keywords=["iphone"],
        channels=["chan_a"],
        blocked_at=NOW,
        blocked_reason="r",
    )

    await repo.ensure_user(1, "new_name")

    user = await get_user(db, 1)
    assert "blocked_at" not in user
    assert "blocked_reason" not in user
    assert user["subscriptions"] == {"electronics": ["phones"]}
    assert user["keywords"] == ["iphone"]
    assert user["channels"] == ["chan_a"]
    assert user["username"] == "new_name"


async def test_ensure_user_creates_new_user_without_blocked_fields(db, repo):
    await repo.ensure_user(5, "fresh")
    user = await get_user(db, 5)
    assert user.get("blocked_at") is None


# ---- (h) my_chat_member ----------------------------------------------------


def member_update(user_id: int, status: str, chat_type: str = "private"):
    user = SimpleNamespace(id=user_id, username="u", first_name="U")
    change = SimpleNamespace(
        from_user=user,
        chat=SimpleNamespace(id=user_id, type=chat_type),
        new_chat_member=SimpleNamespace(status=status),
    )
    return SimpleNamespace(
        effective_user=user,
        effective_chat=SimpleNamespace(id=user_id, type=chat_type),
        my_chat_member=change,
    )


async def test_my_chat_member_kicked_marks_user_blocked(db, bot):
    await add_user(db, 1)

    await bot.on_my_chat_member(member_update(1, "kicked"), SimpleNamespace())

    user = await get_user(db, 1)
    assert user["blocked_at"] is not None
    assert user.get("blocked_reason")


async def test_my_chat_member_member_clears_blocked_flag(db, bot):
    await add_user(db, 1, blocked_at=NOW, blocked_reason="r")

    await bot.on_my_chat_member(member_update(1, "member"), SimpleNamespace())

    user = await get_user(db, 1)
    assert "blocked_at" not in user
    assert "blocked_reason" not in user


async def test_my_chat_member_ignored_outside_private_chat(db, bot):
    await add_user(db, 1)

    await bot.on_my_chat_member(
        member_update(1, "kicked", chat_type="supergroup"), SimpleNamespace()
    )

    assert (await get_user(db, 1)).get("blocked_at") is None
