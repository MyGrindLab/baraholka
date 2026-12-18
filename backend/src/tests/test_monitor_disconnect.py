"""KAN-61: every monitoring run really closes its Telegram connection."""

from unittest.mock import AsyncMock

import pytest

from src.services import monitor


@pytest.fixture
def telegram(db, monkeypatch) -> AsyncMock:
    client = AsyncMock()
    monkeypatch.setattr(monitor, "TelegramClient", lambda *_, **__: client)
    monkeypatch.setattr(monitor, "StringSession", lambda _: None)
    monkeypatch.setattr(monitor.settings, "session_string", "session")
    return client


async def test_disconnect_is_awaited_on_every_run(telegram):
    for _ in range(3):
        await monitor.run_monitoring()

    assert telegram.connect.await_count == 3
    assert telegram.disconnect.await_count == 3


async def test_disconnect_is_awaited_when_the_run_fails(telegram):
    telegram.connect.side_effect = ConnectionError("down")

    with pytest.raises(ConnectionError):
        await monitor.run_monitoring()

    telegram.disconnect.assert_awaited_once()


async def test_disconnect_error_is_not_raised(telegram):
    telegram.disconnect.side_effect = OSError("already closed")
    await monitor.run_monitoring()
    telegram.disconnect.assert_awaited_once()
