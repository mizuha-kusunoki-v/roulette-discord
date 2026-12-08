"""権限の判定。スラッシュコマンドの権限設定 (サーバー側で変えられる) には頼らず、
実行したユーザーの ID で判定する。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands

if TYPE_CHECKING:
    from .bot import RouletteBot


class GuildNotAllowed(app_commands.CheckFailure):
    pass


class NotOperator(app_commands.CheckFailure):
    pass


def ensure_allowed_guild(interaction: discord.Interaction) -> int:
    """許可されたサーバー内の操作かを確かめ、サーバー ID を返す。"""
    bot: RouletteBot = interaction.client  # type: ignore[assignment]
    if interaction.guild_id is None or interaction.guild_id not in bot.settings.guild_ids:
        raise GuildNotAllowed()
    return interaction.guild_id


async def can_operate(interaction: discord.Interaction) -> bool:
    """オーナーか、このサーバーの操作者なら True。"""
    bot: RouletteBot = interaction.client  # type: ignore[assignment]
    if bot.is_bot_owner(interaction.user.id):
        return True
    guild_id = ensure_allowed_guild(interaction)
    session = await bot.sessions.get(guild_id)
    return session.is_operator(interaction.user.id)


async def ensure_operator(interaction: discord.Interaction) -> None:
    if not await can_operate(interaction):
        raise NotOperator()


def operator_only():
    """スラッシュコマンド用: 操作者だけが実行できるようにする。"""

    async def predicate(interaction: discord.Interaction) -> bool:
        await ensure_operator(interaction)
        return True

    # コマンド一覧で「操作者向け」と判定するための目印
    predicate.operator_only = True  # type: ignore[attr-defined]
    return app_commands.check(predicate)


def is_operator_only(command: app_commands.Command) -> bool:
    return any(getattr(check, "operator_only", False) for check in command.checks)
