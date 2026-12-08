"""bot 本体。起動時の準備、コマンドの登録、エラーの返し方。"""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from roulette_core import RouletteError

from .checks import GuildNotAllowed, NotOperator
from .cogs.restriction import RestrictionCog
from .cogs.roulette import RouletteCog
from .config import Settings
from .messages import get_messages
from .operator_flow import OperatorRequestButton, OperatorTransferButton
from .session import SessionBusy, SessionManager
from .store import Store
from .ui import reply
from .views import JoinPanelView

log = logging.getLogger(__name__)


class RouletteBot(commands.Bot):
    def __init__(self, settings: Settings):
        # 特権インテントは使わない。サーバー情報だけを受け取る。
        intents = discord.Intents.none()
        intents.guilds = True
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            # 既定ではどんなメンションも鳴らさない
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.settings = settings
        self.messages = get_messages(settings.tone)
        self.store = Store(settings.data_dir / "roulette.db")
        self.sessions = SessionManager(self.store, participant_limit=settings.participant_limit)
        self.owner_ids: set[int] = set(settings.owner_ids)
        # サーバー ID → {コマンド名: 登録 ID}。コマンド一覧でクリックできるリンクを作るのに使う
        self.command_ids: dict[int, dict[str, int]] = {}
        self.tree.on_error = self.on_app_command_error

    def is_bot_owner(self, user_id: int) -> bool:
        return user_id in self.owner_ids

    @property
    def guild_objects(self) -> list[discord.Object]:
        return [discord.Object(id=g) for g in self.settings.guild_ids]

    async def setup_hook(self) -> None:
        await self.store.open()

        # Discord アプリの所有者 (チームならメンバー全員) をオーナーに加える
        info = await self.application_info()
        if info.team:
            self.owner_ids.update(m.id for m in info.team.members)
        else:
            self.owner_ids.add(info.owner.id)
        log.info("owners: %d", len(self.owner_ids))

        await self.add_cog(RouletteCog(self), guilds=self.guild_objects)
        await self.add_cog(RestrictionCog(self), guilds=self.guild_objects)
        self.add_view(JoinPanelView(self))
        self.add_dynamic_items(OperatorRequestButton, OperatorTransferButton)

        # コマンドは許可したサーバーにだけ登録する。グローバルのコマンドは空にする。
        for guild in self.guild_objects:
            try:
                synced = await self.tree.sync(guild=guild)
                self.command_ids[guild.id] = {c.name: c.id for c in synced}
                log.info("synced %d commands to guild %s", len(synced), guild.id)
            except discord.Forbidden:
                log.warning(
                    "guild %s にコマンドを登録できません。bot が参加しているか、"
                    "招待時に applications.commands を付けたか確認してください",
                    guild.id,
                )
        await self.tree.sync()

    async def on_ready(self) -> None:
        log.info("ready as %s (%s)", self.user, self.user.id if self.user else "?")
        for guild in self.guilds:
            if guild.id not in self.settings.guild_ids:
                log.warning("許可していないサーバーに参加しています: %s", guild.id)

    async def close(self) -> None:
        await super().close()
        await self.store.close()

    # ── エラー ─────────────────────────────────────────────────────────────────

    async def report_error(self, interaction: discord.Interaction, error: Exception) -> None:
        if isinstance(error, app_commands.CommandInvokeError):
            error = error.original
        m = self.messages
        if isinstance(error, GuildNotAllowed):
            text = m.guild_not_allowed if interaction.guild_id else m.guild_only
        elif isinstance(error, NotOperator):
            text = m.not_operator
        elif isinstance(error, SessionBusy):
            text = m.busy_drawing
        elif isinstance(error, RouletteError):
            text = m.core_error(error.message)
        else:
            log.exception("unhandled error", exc_info=error)
            text = m.unexpected_error
        try:
            await reply(interaction, text)
        except discord.HTTPException:
            log.warning("could not send error reply", exc_info=True)

    async def on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        await self.report_error(interaction, error)
