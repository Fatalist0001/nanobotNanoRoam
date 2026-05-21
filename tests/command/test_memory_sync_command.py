from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from nanobot.bus.events import InboundMessage
from nanobot.command.builtin import cmd_memory_sync
from nanobot.command.router import CommandContext
from nanobot.session.manager import Session


class _FakeSessions:
    def __init__(self, session: Session):
        self._session = session

    def get_or_create(self, _key: str) -> Session:
        return self._session

    def save(self, _session: Session) -> None:
        return


class _FakeMS:
    def __init__(self, enabled: bool = False):
        self._enabled = enabled
        self.config_path = Path("/tmp/fake-memory-sync-config.json")
        self.config = SimpleNamespace(repo_url="https://example.com/repo.git")
        self.set_enabled = AsyncMock(side_effect=self._set_enabled)
        self.manual_sync = AsyncMock()

    def is_enabled(self) -> bool:
        return self._enabled

    async def _set_enabled(self, enabled: bool, *, sync_on_enable: bool = False) -> None:
        self._enabled = enabled
        if sync_on_enable:
            await self.manual_sync()


def _ctx(raw: str, ms: _FakeMS, session: Session | None = None) -> CommandContext:
    msg = InboundMessage(channel="cli", sender_id="u1", chat_id="direct", content=raw)
    session = session or Session(key=msg.session_key)
    loop = SimpleNamespace(memory_sync=ms, sessions=_FakeSessions(session))
    args = raw[len("/memory-sync"):].strip() if raw.startswith("/memory-sync") else ""
    return CommandContext(msg=msg, session=session, key=msg.session_key, raw=raw, args=args, loop=loop)


@pytest.mark.asyncio
async def test_memory_sync_status() -> None:
    ms = _FakeMS(enabled=False)
    out = await cmd_memory_sync(_ctx("/memory-sync", ms))
    assert "Status: `disabled`" in out.content


@pytest.mark.asyncio
async def test_memory_sync_enable_requires_confirmation() -> None:
    ms = _FakeMS(enabled=False)
    session = Session(key="cli:direct")

    out = await cmd_memory_sync(_ctx("/memory-sync on", ms, session=session))
    assert "on confirm" in out.content
    assert session.metadata.get("memory_sync_enable_confirm_pending") is True


@pytest.mark.asyncio
async def test_memory_sync_on_confirm_enables_without_pull() -> None:
    ms = _FakeMS(enabled=False)
    session = Session(
        key="cli:direct",
        metadata={"memory_sync_enable_confirm_pending": True},
    )

    out = await cmd_memory_sync(_ctx("/memory-sync on confirm", ms, session=session))

    ms.set_enabled.assert_awaited_once_with(True, sync_on_enable=False)
    assert ms.is_enabled() is True
    assert "without remote pull" in out.content
    assert "memory_sync_enable_confirm_pending" not in session.metadata


@pytest.mark.asyncio
async def test_memory_sync_on_sync_enables_and_syncs() -> None:
    ms = _FakeMS(enabled=False)
    session = Session(
        key="cli:direct",
        metadata={"memory_sync_enable_confirm_pending": True},
    )

    out = await cmd_memory_sync(_ctx("/memory-sync on sync", ms, session=session))

    ms.set_enabled.assert_awaited_once_with(True, sync_on_enable=True)
    ms.manual_sync.assert_awaited_once()
    assert "enabled and synced from remote" in out.content


@pytest.mark.asyncio
async def test_memory_sync_off_disables() -> None:
    ms = _FakeMS(enabled=True)
    out = await cmd_memory_sync(_ctx("/memory-sync off", ms))

    ms.set_enabled.assert_awaited_once_with(False)
    assert ms.is_enabled() is False
    assert "disabled" in out.content
