"""ボタン付きのメッセージ (参加パネル・確認)。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Awaitable, Callable

import discord

from .checks import ensure_allowed_guild
from .session import GuildSession, JoinResult
from .ui import EMBED_COLOR, reply

if TYPE_CHECKING:
    from .bot import RouletteBot

log = logging.getLogger(__name__)

PANEL_JOIN_ID = "roulette:panel:join"
PANEL_LEAVE_ID = "roulette:panel:leave"


def panel_embed(bot: "RouletteBot", session: GuildSession) -> discord.Embed:
    m = bot.messages
    embed = discord.Embed(title=m.panel_title, description=m.panel_description, color=EMBED_COLOR)
    embed.add_field(
        name=m.panel_count_label,
        value=m.panel_count_value.format(
            count=len(session.participants), limit=session.participant_limit
        ),
    )
    return embed


class JoinPanelView(discord.ui.View):
    """参加・退出ボタン。custom_id が固定なので、bot を再起動しても押せる。"""

    def __init__(self, bot: "RouletteBot"):
        super().__init__(timeout=None)
        self.bot = bot
        self.join_button.label = bot.messages.panel_join_button
        self.leave_button.label = bot.messages.panel_leave_button

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        ensure_allowed_guild(interaction)
        return True

    async def on_error(self, interaction: discord.Interaction, error: Exception, item) -> None:
        await self.bot.report_error(interaction, error)

    async def _refresh_panel(self, interaction: discord.Interaction, session: GuildSession, text: str):
        # パネルの人数表示を更新しつつ、押した人にだけ結果を伝える
        await interaction.response.edit_message(embed=panel_embed(self.bot, session), view=self)
        await reply(interaction, text)

    @discord.ui.button(style=discord.ButtonStyle.success, custom_id=PANEL_JOIN_ID)
    async def join_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        m = self.bot.messages
        session = await self.bot.sessions.get(ensure_allowed_guild(interaction))
        async with session.transaction():
            result = session.join(interaction.user.id, interaction.user.display_name)
        text = {
            JoinResult.JOINED: m.joined,
            JoinResult.ALREADY: m.already_joined,
            JoinResult.FULL: m.full.format(limit=session.participant_limit),
        }[result]
        await self._refresh_panel(interaction, session, text)

    @discord.ui.button(style=discord.ButtonStyle.secondary, custom_id=PANEL_LEAVE_ID)
    async def leave_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        m = self.bot.messages
        session = await self.bot.sessions.get(ensure_allowed_guild(interaction))
        async with session.transaction():
            left = session.leave(interaction.user.id)
        await self._refresh_panel(interaction, session, m.left if left else m.not_joined)


class ConfirmView(discord.ui.View):
    """実行した本人だけが押せる「実行する / やめる」の確認。"""

    def __init__(
        self,
        bot: "RouletteBot",
        owner_id: int,
        *,
        confirm_label: str,
        cancel_label: str,
        cancelled_text: str,
        on_confirm: Callable[[discord.Interaction], Awaitable[None]],
        timeout: float = 60,
    ):
        super().__init__(timeout=timeout)
        self.bot = bot
        self.owner_id = owner_id
        self._on_confirm = on_confirm
        self._cancelled_text = cancelled_text
        self.origin: discord.Interaction | None = None
        self.confirm_button.label = confirm_label
        self.cancel_button.label = cancel_label

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await reply(interaction, self.bot.messages.confirm_not_yours)
            return False
        return True

    async def on_error(self, interaction: discord.Interaction, error: Exception, item) -> None:
        await self.bot.report_error(interaction, error)

    async def on_timeout(self) -> None:
        if self.origin is not None:
            try:
                await self.origin.edit_original_response(
                    content=self.bot.messages.confirm_timeout, view=None
                )
            except discord.HTTPException:
                pass

    @discord.ui.button(style=discord.ButtonStyle.danger)
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await self._on_confirm(interaction)

    @discord.ui.button(style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content=self._cancelled_text, view=None)
