"""サーバーごとの抽選セッション。コアのエンジン・操作者・表示名をまとめて持つ。"""

from __future__ import annotations

import asyncio
import enum
import random
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncIterator, Callable, Dict

from roulette_core import RestrictionEngine, RouletteEngine

from .store import GuildData, Store


class SessionBusy(Exception):
    """抽選の演出中など、同時に行えない操作が進行中。"""


class JoinResult(enum.Enum):
    JOINED = "joined"
    ALREADY = "already"
    FULL = "full"


class GuildSession:
    """1つのサーバーの状態。

    状態を変えるときは必ず ``async with session.transaction():`` の中で行う。
    サーバーごとのロックで直列化され、抜けるときに SQLite に保存される。
    途中で例外が出たら、変更前の状態に戻す。
    """

    def __init__(
        self,
        guild_id: int,
        data: GuildData,
        store: Store,
        *,
        participant_limit: int,
        rng: random.Random | None = None,
    ):
        self.guild_id = guild_id
        self.store = store
        self.participant_limit = participant_limit
        self.lock = asyncio.Lock()
        self.rng = rng or random.Random()
        # 抽選の演出中は True。演出は数秒かかるのでロックは持たず、このフラグで
        # 抽選・履歴削除・新規開催の二重実行を防ぐ。参加・退出は止めない。
        self.busy = False
        self._load(data)

    def _load(self, data: GuildData) -> None:
        self.operators: list[str] = list(data.operators)
        self.names: Dict[str, str] = dict(data.names)
        self.session_started_at = data.session_started_at
        self.roulette = RouletteEngine(
            data.roulette, self.rng, participant_limit=self.participant_limit
        )
        self.restriction = RestrictionEngine(data.restriction, self.rng)

    def snapshot(self) -> GuildData:
        return GuildData(
            roulette=self.roulette.state,
            restriction=self.restriction.state,
            operators=list(self.operators),
            names=dict(self.names),
            session_started_at=self.session_started_at,
        )

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator["GuildSession"]:
        async with self.lock:
            backup = self.snapshot().model_copy(deep=True)
            try:
                yield self
                await self.store.save(self.guild_id, self.snapshot())
            except BaseException:
                self._load(backup)
                raise

    def ensure_not_busy(self) -> None:
        if self.busy:
            raise SessionBusy()

    @asynccontextmanager
    async def exclusive(self) -> AsyncIterator["GuildSession"]:
        """演出など、ほかの排他操作と重ねてはいけない処理を囲む。"""
        # 確認と設定の間に await を挟まないので、asyncio では競合しない
        self.ensure_not_busy()
        self.busy = True
        try:
            yield self
        finally:
            self.busy = False

    # ── 表示名 ─────────────────────────────────────────────────────────────────

    def remember_name(self, user_id: int | str, name: str) -> None:
        self.names[str(user_id)] = name

    def display_name(self, user_id: int | str) -> str:
        return self.names.get(str(user_id), f"ID:{user_id}")

    # ── 参加者 ─────────────────────────────────────────────────────────────────

    @property
    def participants(self) -> list[str]:
        return self.roulette.state.participants

    def is_participant(self, user_id: int | str) -> bool:
        return str(user_id) in self.participants

    def join(self, user_id: int | str, name: str) -> JoinResult:
        uid = str(user_id)
        self.remember_name(uid, name)
        if uid in self.participants:
            return JoinResult.ALREADY
        if len(self.participants) >= self.participant_limit:
            return JoinResult.FULL
        self.roulette.add_participants([uid])
        return JoinResult.JOINED

    def leave(self, user_id: int | str) -> bool:
        return bool(self.roulette.remove_participants([str(user_id)]))

    # ── 操作者 ─────────────────────────────────────────────────────────────────

    def is_operator(self, user_id: int | str) -> bool:
        return str(user_id) in self.operators

    def add_operator(self, user_id: int | str, name: str) -> bool:
        uid = str(user_id)
        self.remember_name(uid, name)
        if uid in self.operators:
            return False
        self.operators.append(uid)
        return True

    def remove_operator(self, user_id: int | str) -> bool:
        uid = str(user_id)
        if uid not in self.operators:
            return False
        self.operators.remove(uid)
        return True

    # ── 開催 ───────────────────────────────────────────────────────────────────

    def new_session(self) -> None:
        """開催データを消す。操作者・抽選設定・縛りの項目と除外回数は残す。"""
        self.roulette.new_session()
        self.restriction.reset()
        self.restriction.state.history = []
        for item in self.restriction.state.items:
            item.use_count = 0
        keep = set(self.operators)
        self.names = {uid: n for uid, n in self.names.items() if uid in keep}
        self.session_started_at = datetime.now(timezone.utc).isoformat()


class SessionManager:
    def __init__(
        self,
        store: Store,
        *,
        participant_limit: int,
        rng_factory: Callable[[], random.Random] = random.Random,
    ):
        self.store = store
        self.participant_limit = participant_limit
        self._rng_factory = rng_factory
        self._sessions: Dict[int, GuildSession] = {}
        self._lock = asyncio.Lock()

    async def get(self, guild_id: int) -> GuildSession:
        session = self._sessions.get(guild_id)
        if session is not None:
            return session
        async with self._lock:
            session = self._sessions.get(guild_id)
            if session is None:
                data = await self.store.load(guild_id) or GuildData()
                session = GuildSession(
                    guild_id,
                    data,
                    self.store,
                    participant_limit=self.participant_limit,
                    rng=self._rng_factory(),
                )
                self._sessions[guild_id] = session
            return session
