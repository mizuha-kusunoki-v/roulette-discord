"""/roulette コマンド (参加・参加者の管理・操作者の管理・開催)。"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, List

import discord
from discord import app_commands
from discord.ext import commands

from ..checks import ensure_allowed_guild, operator_only
from ..draw_display import draw_embed, selected_mentions
from ..session import GuildSession, JoinResult
from ..ui import EMBED_COLOR, NO_MENTIONS, list_embeds, mention, reply, truncate
from ..views import ConfirmView, JoinPanelView, panel_embed

if TYPE_CHECKING:
    from ..bot import RouletteBot

log = logging.getLogger(__name__)

# Discord 版は主催なしの 2対2 だけを使う
DRAW_MODE = "standard_4"

# 演出でメッセージを書き換える間隔 (秒)。Discord のレート制限に配慮して 1 秒以上にする。
REVEAL_INTERVAL = 1.2


class RouletteCog(commands.GroupCog, group_name="roulette", group_description="チーム対戦メンバー抽選"):
    def __init__(self, bot: "RouletteBot", *, reveal_interval: float = REVEAL_INTERVAL):
        self.bot = bot
        self.m = bot.messages
        self.reveal_interval = reveal_interval
        super().__init__()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        ensure_allowed_guild(interaction)
        return True

    async def _session(self, interaction: discord.Interaction) -> GuildSession:
        return await self.bot.sessions.get(ensure_allowed_guild(interaction))

    # ── オートコンプリート ─────────────────────────────────────────────────────

    async def _choices(
        self, interaction: discord.Interaction, current: str, user_ids: List[str]
    ) -> List[app_commands.Choice[str]]:
        session = await self._session(interaction)
        current = current.strip().lower()
        choices = []
        for uid in user_ids:
            name = session.display_name(uid)
            if current and current not in name.lower() and current not in uid:
                continue
            choices.append(app_commands.Choice(name=truncate(name, 100), value=uid))
            if len(choices) >= 25:
                break
        return choices

    async def participant_autocomplete(self, interaction: discord.Interaction, current: str):
        session = await self._session(interaction)
        return await self._choices(interaction, current, list(session.participants))

    async def operator_autocomplete(self, interaction: discord.Interaction, current: str):
        session = await self._session(interaction)
        return await self._choices(interaction, current, list(session.operators))

    # ── 参加 (誰でも) ──────────────────────────────────────────────────────────

    @app_commands.command(name="参加", description="抽選に参加します")
    async def join(self, interaction: discord.Interaction):
        session = await self._session(interaction)
        async with session.transaction():
            result = session.join(interaction.user.id, interaction.user.display_name)
        await reply(interaction, {
            JoinResult.JOINED: self.m.joined,
            JoinResult.ALREADY: self.m.already_joined,
            JoinResult.FULL: self.m.full.format(limit=session.participant_limit),
        }[result])

    @app_commands.command(name="退出", description="抽選から抜けます")
    async def leave(self, interaction: discord.Interaction):
        session = await self._session(interaction)
        async with session.transaction():
            left = session.leave(interaction.user.id)
        await reply(interaction, self.m.left if left else self.m.not_joined)

    # ── 参加パネル・参加者の管理 (操作者) ─────────────────────────────────────

    @app_commands.command(name="参加パネル", description="参加・退出ボタン付きのメッセージを出します (操作者)")
    @operator_only()
    async def panel(self, interaction: discord.Interaction):
        session = await self._session(interaction)
        await interaction.response.send_message(
            embed=panel_embed(self.bot, session),
            view=JoinPanelView(self.bot),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @app_commands.command(name="参加者追加", description="メンバーを参加者に追加します (操作者)")
    @app_commands.rename(member="メンバー")
    @app_commands.describe(member="追加するメンバー")
    @operator_only()
    async def add_participant(self, interaction: discord.Interaction, member: discord.Member):
        if member.bot:
            await reply(interaction, self.m.bots_cannot_join)
            return
        session = await self._session(interaction)
        async with session.transaction():
            result = session.join(member.id, member.display_name)
        user = mention(member.id)
        await reply(interaction, {
            JoinResult.JOINED: self.m.participant_added.format(user=user),
            JoinResult.ALREADY: self.m.participant_already.format(user=user),
            JoinResult.FULL: self.m.full.format(limit=session.participant_limit),
        }[result])

    @app_commands.command(name="参加者削除", description="参加者を外します (操作者)")
    @app_commands.rename(user_id="参加者")
    @app_commands.describe(user_id="外す参加者")
    @app_commands.autocomplete(user_id=participant_autocomplete)
    @operator_only()
    async def remove_participant(self, interaction: discord.Interaction, user_id: str):
        session = await self._session(interaction)
        async with session.transaction():
            removed = session.leave(user_id)
        if not removed:
            await reply(interaction, self.m.participant_not_found)
            return
        await reply(interaction, self.m.participant_removed.format(user=mention(user_id)))

    @app_commands.command(name="参加者一覧", description="参加者の一覧を表示します (操作者)")
    @operator_only()
    async def list_participants(self, interaction: discord.Interaction):
        session = await self._session(interaction)
        ids = session.participants
        lines = [f"{i}. {mention(uid)} ({session.display_name(uid)})" for i, uid in enumerate(ids, 1)]
        await reply(
            interaction,
            embeds=list_embeds(
                self.m.participants_title.format(count=len(ids)), lines, self.m.participants_empty
            ),
        )

    # ── 操作者の管理 (操作者) ─────────────────────────────────────────────────

    @app_commands.command(name="操作者追加", description="bot を操作できる人を登録します (操作者)")
    @app_commands.rename(member="メンバー")
    @app_commands.describe(member="登録するメンバー")
    @operator_only()
    async def add_operator(self, interaction: discord.Interaction, member: discord.Member):
        user = mention(member.id)
        if self.bot.is_bot_owner(member.id):
            await reply(interaction, self.m.operator_is_owner.format(user=user))
            return
        session = await self._session(interaction)
        async with session.transaction():
            added = session.add_operator(member.id, member.display_name)
        await reply(
            interaction,
            (self.m.operator_added if added else self.m.operator_already).format(user=user),
        )

    @app_commands.command(name="操作者削除", description="操作者の登録を外します (操作者)")
    @app_commands.rename(user_id="操作者")
    @app_commands.describe(user_id="外す操作者")
    @app_commands.autocomplete(user_id=operator_autocomplete)
    @operator_only()
    async def remove_operator(self, interaction: discord.Interaction, user_id: str):
        session = await self._session(interaction)
        async with session.transaction():
            removed = session.remove_operator(user_id)
        text = self.m.operator_removed if removed else self.m.operator_not_found
        await reply(interaction, text.format(user=mention(user_id) if user_id.isdigit() else user_id))

    @app_commands.command(name="操作者一覧", description="オーナーと操作者の一覧を表示します (操作者)")
    @operator_only()
    async def list_operators(self, interaction: discord.Interaction):
        session = await self._session(interaction)
        owners = sorted(self.bot.owner_ids)
        embed = discord.Embed(title=self.m.operators_title, color=EMBED_COLOR)
        embed.add_field(
            name=self.m.operators_owner_label,
            value="\n".join(mention(u) for u in owners) or self.m.operators_none,
            inline=False,
        )
        embed.add_field(
            name=self.m.operators_registered_label,
            value=truncate(
                "\n".join(f"{mention(u)} ({session.display_name(u)})" for u in session.operators)
                or self.m.operators_none,
                1024,
            ),
            inline=False,
        )
        await reply(interaction, embed=embed)

    # ── 抽選 (操作者) ──────────────────────────────────────────────────────────

    @app_commands.command(name="抽選", description="参加者から 2対2 のチームを抽選します (操作者)")
    @operator_only()
    async def draw(self, interaction: discord.Interaction):
        session = await self._session(interaction)
        async with session.exclusive():
            # 抽選と記録はロックの中で一度に行う。演出はその後で、ロックの外で行う。
            async with session.transaction():
                result = session.roulette.draw(DRAW_MODE)
                session.roulette.presentation_complete(session.roulette.state.round_id)
            state = session.roulette.state
            reasons = dict(state.last_selection_reasons)
            reveal_order = list(state.spin_order)
            selected = list(state.last_players)
            number, count = len(state.history), len(state.participants)

            def embed(revealed) -> discord.Embed:
                return draw_embed(
                    session, self.m, result, reasons, revealed,
                    number=number, participant_count=count,
                )

            await interaction.response.send_message(embed=embed(set()), allowed_mentions=NO_MENTIONS)
            await self._reveal(interaction, reveal_order, embed)

        if self.bot.settings.mention_selected:
            content, allowed = selected_mentions(self.m, selected)
            await interaction.followup.send(content, allowed_mentions=allowed)

    async def _reveal(self, interaction: discord.Interaction, order: List[str], embed) -> None:
        """1人ずつ名前を出していく。書き換えに失敗したら、最終結果だけを出す。"""
        revealed: set[str] = set()
        for player in order:
            await asyncio.sleep(self.reveal_interval)
            revealed.add(player)
            try:
                await interaction.edit_original_response(embed=embed(revealed))
            except discord.HTTPException:
                log.warning("演出の書き換えに失敗しました", exc_info=True)
                break
        if len(revealed) < len(order):
            try:
                await interaction.edit_original_response(embed=embed(set(order)))
            except discord.HTTPException:
                await interaction.followup.send(embed=embed(set(order)), allowed_mentions=NO_MENTIONS)

    # ── 開催 (操作者) ──────────────────────────────────────────────────────────

    @app_commands.command(name="新規開催", description="参加者と抽選の記録を消して、新しい開催を始めます (操作者)")
    @operator_only()
    async def new_session(self, interaction: discord.Interaction):
        session = await self._session(interaction)

        async def confirmed(button_interaction: discord.Interaction) -> None:
            async with session.transaction():
                session.ensure_not_busy()
                session.new_session()
            await button_interaction.response.edit_message(content=self.m.new_session_done, view=None)
            await button_interaction.followup.send(
                self.m.new_session_announce,
                allowed_mentions=discord.AllowedMentions.none(),
            )

        view = ConfirmView(
            self.bot,
            interaction.user.id,
            confirm_label=self.m.new_session_confirm_button,
            cancel_label=self.m.new_session_cancel_button,
            cancelled_text=self.m.new_session_cancelled,
            on_confirm=confirmed,
        )
        await reply(interaction, self.m.new_session_confirm, view=view)
        view.origin = interaction
