"""サーバーごとの状態を SQLite に JSON で保存する。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import aiosqlite
from pydantic import BaseModel

from roulette_core import RestrictionState, RouletteState

SCHEMA_VERSION = 1


class GuildData(BaseModel):
    """1つのサーバー (Discord のギルド) が持つ状態。"""

    version: int = SCHEMA_VERSION
    roulette: RouletteState = RouletteState()
    restriction: RestrictionState = RestrictionState()
    # bot を操作できる人 (ユーザー ID)。オーナーはここに入れなくても操作できる。
    operators: List[str] = []
    # ユーザー ID → 最後に見た表示名。退出したメンバーの表示に使う。
    names: Dict[str, str] = {}
    # 今の開催を始めた日時 (ISO8601)
    session_started_at: str | None = None


class Store:
    def __init__(self, path: Path):
        self.path = path
        self._db: aiosqlite.Connection | None = None

    async def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.path)
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS guild_state (
                guild_id   TEXT PRIMARY KEY,
                data       TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    @property
    def db(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("Store is not open")
        return self._db

    async def load(self, guild_id: int) -> GuildData | None:
        async with self.db.execute(
            "SELECT data FROM guild_state WHERE guild_id = ?", (str(guild_id),)
        ) as cur:
            row = await cur.fetchone()
        return GuildData.model_validate_json(row[0]) if row else None

    async def save(self, guild_id: int, data: GuildData) -> None:
        await self.db.execute(
            """
            INSERT INTO guild_state (guild_id, data, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at
            """,
            (str(guild_id), data.model_dump_json(), datetime.now(timezone.utc).isoformat()),
        )
        await self.db.commit()
