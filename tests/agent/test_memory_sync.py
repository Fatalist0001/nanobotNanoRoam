from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from nanobot.agent.memory_sync import MemorySyncService


def test_memory_sync_creates_default_workspace_config(tmp_path: Path) -> None:
    service = MemorySyncService(tmp_path)
    assert service.config_path.exists()
    assert "memory/history.jsonl" in service.config.tracked_files
    assert service.config.enabled is False


@pytest.mark.asyncio
async def test_memory_sync_startup_sync_runs_once(tmp_path: Path) -> None:
    service = MemorySyncService(tmp_path)
    service.config.enabled = True
    service._sync_from_remote_once = AsyncMock()

    await service.ensure_startup_sync()
    await service.ensure_startup_sync()

    service._sync_from_remote_once.assert_awaited_once()


@pytest.mark.asyncio
async def test_memory_sync_set_enabled_with_sync_calls_manual_sync(tmp_path: Path) -> None:
    service = MemorySyncService(tmp_path)
    service.manual_sync = AsyncMock()

    await service.set_enabled(True, sync_on_enable=True)

    assert service.is_enabled() is True
    service.manual_sync.assert_awaited_once()


@pytest.mark.asyncio
async def test_memory_sync_exports_workspace_files_to_repo(tmp_path: Path) -> None:
    service = MemorySyncService(tmp_path)
    service.config.enabled = True
    service.config.repo_dir = "sync_repo"
    service.config.tracked_files = ["SOUL.md", "memory/MEMORY.md"]

    (tmp_path / "SOUL.md").write_text("soul", encoding="utf-8")
    (tmp_path / "memory").mkdir(parents=True, exist_ok=True)
    (tmp_path / "memory" / "MEMORY.md").write_text("memory", encoding="utf-8")

    await service._export_workspace_files_to_repo()

    assert (tmp_path / "sync_repo" / "SOUL.md").read_text(encoding="utf-8") == "soul"
    assert (tmp_path / "sync_repo" / "memory" / "MEMORY.md").read_text(encoding="utf-8") == "memory"
