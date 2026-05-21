"""Cross-device synchronization for nanobot's original memory files."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

from loguru import logger


@dataclass(slots=True)
class MemorySyncConfig:
    enabled: bool = False
    repo_url: str = ""
    branch: str = "main"
    repo_dir: str = "memory/sync_repo"
    tracked_files: list[str] = field(
        default_factory=lambda: [
            "SOUL.md",
            "USER.md",
            "memory/MEMORY.md",
            "memory/history.jsonl",
            "memory/.cursor",
            "memory/.dream_cursor",
        ]
    )


class MemorySyncService:
    """Sync original memory files through a dedicated Git repository."""

    def __init__(self, workspace: Path):
        self.workspace = workspace
        self.config_path = workspace / "memory" / "memory_sync_config.json"
        self.config = self._load_or_create_config()
        self._startup_synced = False
        self._lock = asyncio.Lock()

    @property
    def repo_path(self) -> Path:
        return self.workspace / self.config.repo_dir

    def is_enabled(self) -> bool:
        return self.config.enabled

    async def set_enabled(self, enabled: bool, *, sync_on_enable: bool = False) -> None:
        """Enable/disable syncing at runtime and persist config."""
        self.config.enabled = enabled
        self._save_config()
        if not enabled:
            return
        # Mark startup as handled for this running session.
        self._startup_synced = True
        if sync_on_enable:
            await self.manual_sync()

    async def ensure_startup_sync(self) -> None:
        """Run one-time startup pull and import of memory files."""
        if self._startup_synced:
            return
        async with self._lock:
            if self._startup_synced:
                return
            if self.config.enabled:
                await self._sync_from_remote_once()
            self._startup_synced = True

    async def manual_sync(self) -> None:
        """Explicitly pull from remote and apply to local workspace memory files."""
        if not self.config.enabled:
            return
        async with self._lock:
            await self._sync_from_remote_once()
            self._startup_synced = True

    async def on_task_completed(self) -> None:
        """Export current memory files and push when there are changes."""
        if not self.config.enabled:
            return
        async with self._lock:
            await self._export_workspace_files_to_repo()
            await self._git_add_tracked()
            if not await self._has_staged_or_worktree_changes():
                return
            c_code, _, c_err = await self._run_cmd(
                ["git", "-C", str(self.repo_path), "commit", "-m", "memory-sync: update memory files"]
            )
            if c_code != 0:
                logger.warning("Memory sync commit failed: {}", c_err.strip())
                return
            p_code, _, p_err = await self._run_cmd(
                ["git", "-C", str(self.repo_path), "push", "origin", self.config.branch]
            )
            if p_code != 0:
                logger.warning("Memory sync push failed: {}", p_err.strip())

    def _load_or_create_config(self) -> MemorySyncConfig:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.config_path.exists():
            default = MemorySyncConfig()
            self.config_path.write_text(
                json.dumps(asdict(default), indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            return default
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("Memory sync config is invalid: {}", self.config_path)
            return MemorySyncConfig()

        tracked = raw.get("tracked_files")
        if not isinstance(tracked, list) or not tracked:
            tracked = MemorySyncConfig().tracked_files
        return MemorySyncConfig(
            enabled=bool(raw.get("enabled", False)),
            repo_url=str(raw.get("repo_url", "")),
            branch=str(raw.get("branch", "main")),
            repo_dir=str(raw.get("repo_dir", "memory/sync_repo")),
            tracked_files=[str(p) for p in tracked],
        )

    def _save_config(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            json.dumps(asdict(self.config), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    async def _sync_from_remote_once(self) -> None:
        if not self.config.repo_url.strip():
            logger.warning("Memory sync enabled, but repo_url is empty")
            return

        repo = self.repo_path
        if not repo.exists():
            repo.parent.mkdir(parents=True, exist_ok=True)
            code, _, err = await self._run_cmd(
                ["git", "clone", "-b", self.config.branch, self.config.repo_url, str(repo)]
            )
            if code != 0:
                logger.warning("Memory sync clone failed: {}", err.strip())
                return
        elif not (repo / ".git").exists():
            logger.warning("Memory sync repo_dir exists but is not a git repo: {}", repo)
            return

        await self._run_cmd(["git", "-C", str(repo), "fetch", "origin", self.config.branch])
        l_code, l_out, _ = await self._run_cmd(["git", "-C", str(repo), "rev-parse", "HEAD"])
        r_code, r_out, _ = await self._run_cmd(
            ["git", "-C", str(repo), "rev-parse", f"origin/{self.config.branch}"]
        )
        if l_code != 0 or r_code != 0:
            return
        if l_out.strip() != r_out.strip():
            code, _, err = await self._run_cmd(
                ["git", "-C", str(repo), "pull", "--rebase", "origin", self.config.branch]
            )
            if code != 0:
                logger.warning("Memory sync pull failed: {}", err.strip())
                return

        await self._import_repo_files_to_workspace()

    async def _import_repo_files_to_workspace(self) -> None:
        for rel in self.config.tracked_files:
            src = self.repo_path / rel
            if not src.exists() or not src.is_file():
                continue
            dst = self.workspace / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    async def _export_workspace_files_to_repo(self) -> None:
        self.repo_path.mkdir(parents=True, exist_ok=True)
        for rel in self.config.tracked_files:
            src = self.workspace / rel
            dst = self.repo_path / rel
            if src.exists() and src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

    async def _git_add_tracked(self) -> None:
        for rel in self.config.tracked_files:
            await self._run_cmd(["git", "-C", str(self.repo_path), "add", rel])

    async def _has_staged_or_worktree_changes(self) -> bool:
        code, out, _ = await self._run_cmd(["git", "-C", str(self.repo_path), "status", "--porcelain"])
        if code != 0:
            return False
        return bool(out.strip())

    async def _run_cmd(self, cmd: list[str]) -> tuple[int, str, str]:
        def _exec() -> tuple[int, str, str]:
            try:
                env = dict()
                env.update({"GIT_TERMINAL_PROMPT": "0"})
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    check=False,
                    env={**os.environ, **env},
                )
                return res.returncode, res.stdout, res.stderr
            except Exception as exc:
                return 1, "", str(exc)

        return await asyncio.to_thread(_exec)
