"""操作者の申請と譲渡のボタン。

ボタンの custom_id に、誰の申請か・誰から誰への譲渡かを埋め込む (DynamicItem)。
そのため、待っている申請を保存しなくても、bot を再起動した後でもボタンが押せる。
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import discord

from .checks import can_operate, ensure_allowed_guild
from .ui import NO_MENTIONS, mention, reply

if TYPE_CHECKING:
    from .bot import RouletteBot


def _bot(interaction: discord.Interaction) -> "RouletteBot":
    return interaction.client  # type: ignore[return-value]


async def _finish(interaction: discord.Interaction, content: str) -> None:
    """申請・申し出のメッセージを結果に書き換え、ボタンを消す。"""
    await interaction.response.edit_message(content=content, view=None, allowed_mentions=NO_MENTIONS)


class OperatorRequestButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"roulette:opreq:(?P<action>approve|deny):(?P<uid>\d+)",
):
    """操作者の申請への「承認する / 見送る」。押せるのは操作者かオーナー。"""

    def __init__(self, action: str, user_id: int, label: str = "") -> None:
        style = discord.ButtonStyle.success if action == "approve" else discord.ButtonStyle.secondary
        super().__init__(discord.ui.Button(
            label=label or action, style=style, custom_id=f"roulette:opreq:{action}:{user_id}"))
        self.action = action
        self.user_id = user_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match[str], /):
        return cls(match["action"], int(match["uid"]))

    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        try:
            ensure_allowed_guild(interaction)
            if not await can_operate(interaction):
                await reply(interaction, _bot(interaction).messages.not_operator)
                return False
        except Exception as exc:  # noqa: BLE001
            await _bot(interaction).report_error(interaction, exc)
            return False
        return True

    async def callback(self, interaction: discord.Interaction) -> None:
        bot = _bot(interaction)
        try:
            await self._handle(interaction, bot)
        except Exception as exc:  # noqa: BLE001
            await bot.report_error(interaction, exc)

    async def _handle(self, interaction: discord.Interaction, bot: "RouletteBot") -> None:
        m = bot.messages
        user, by = mention(self.user_id), mention(interaction.user.id)
        if self.action == "deny":
            await _finish(interaction, m.op_request_denied.format(user=user, by=by))
            return
        if bot.is_bot_owner(self.user_id):
            await _finish(interaction, m.operator_is_owner.format(user=user))
            return
        session = await bot.sessions.get(ensure_allowed_guild(interaction))
        async with session.transaction():
            added = session.add_operator(self.user_id, session.display_name(self.user_id))
        text = m.op_request_approved if added else m.operator_already
        await _finish(interaction, text.format(user=user, by=by))


class OperatorTransferButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"roulette:optransfer:(?P<action>accept|decline):(?P<src>\d+):(?P<dst>\d+)",
):
    """操作者の譲渡への「引き受ける / 断る」。押せるのは指名された人だけ。"""

    def __init__(self, action: str, from_id: int, to_id: int, label: str = "") -> None:
        style = discord.ButtonStyle.primary if action == "accept" else discord.ButtonStyle.secondary
        super().__init__(discord.ui.Button(
            label=label or action, style=style,
            custom_id=f"roulette:optransfer:{action}:{from_id}:{to_id}"))
        self.action = action
        self.from_id = from_id
        self.to_id = to_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match[str], /):
        return cls(match["action"], int(match["src"]), int(match["dst"]))

    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        if interaction.user.id != self.to_id:
            await reply(interaction, _bot(interaction).messages.op_transfer_not_target)
            return False
        return True

    async def callback(self, interaction: discord.Interaction) -> None:
        bot = _bot(interaction)
        try:
            await self._handle(interaction, bot)
        except Exception as exc:  # noqa: BLE001
            await bot.report_error(interaction, exc)

    async def _handle(self, interaction: discord.Interaction, bot: "RouletteBot") -> None:
        m = bot.messages
        to, from_ = mention(self.to_id), mention(self.from_id)
        if self.action == "decline":
            await _finish(interaction, m.op_transfer_declined.format(to=to))
            return
        session = await bot.sessions.get(ensure_allowed_guild(interaction))
        async with session.transaction():
            # 申し出の後に、譲渡した人が外されていたら無効にする
            valid = session.is_operator(self.from_id)
            if valid:
                session.add_operator(self.to_id, interaction.user.display_name)
                session.remove_operator(self.from_id)
        text = m.op_transfer_done if valid else m.op_transfer_stale
        await _finish(interaction, text.format(to=to, from_=from_))


def request_view(bot: "RouletteBot", user_id: int) -> discord.ui.View:
    m = bot.messages
    view = discord.ui.View(timeout=None)
    view.add_item(OperatorRequestButton("approve", user_id, m.op_request_approve_button))
    view.add_item(OperatorRequestButton("deny", user_id, m.op_request_deny_button))
    return view


def transfer_view(bot: "RouletteBot", from_id: int, to_id: int) -> discord.ui.View:
    m = bot.messages
    view = discord.ui.View(timeout=None)
    view.add_item(OperatorTransferButton("accept", from_id, to_id, m.op_transfer_accept_button))
    view.add_item(OperatorTransferButton("decline", from_id, to_id, m.op_transfer_decline_button))
    return view
