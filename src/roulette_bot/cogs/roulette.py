"""/roulette コマンド (参加・参加者の管理・操作者の管理・開催)。"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from typing import TYPE_CHECKING, List

import discord
from discord import app_commands
from discord.ext import commands

from ..checks import can_operate, ensure_allowed_guild, is_operator_only, operator_only
from ..draw_display import draw_embed, safe_name, selected_mentions
from ..operator_flow import request_view, transfer_view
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

    async def forced_autocomplete(self, interaction: discord.Interaction, current: str):
        session = await self._session(interaction)
        return await self._choices(interaction, current, list(session.roulette.state.forced_players))

    async def excluded_autocomplete(self, interaction: discord.Interaction, current: str):
        session = await self._session(interaction)
        return await self._choices(interaction, current, list(session.roulette.state.excluded_players))

    async def history_autocomplete(self, interaction: discord.Interaction, current: str):
        session = await self._session(interaction)
        history = session.roulette.state.history
        current = current.strip().lower()
        choices = []
        for number in range(len(history), 0, -1):  # 新しい順
            name = truncate(self._history_choice(session, number), 100)
            if current and current not in name.lower():
                continue
            choices.append(app_commands.Choice(name=name, value=history[number - 1].round_id))
            if len(choices) >= 25:
                break
        return choices

    # ── 表示の部品 ─────────────────────────────────────────────────────────────

    def _team_label(self, team: str) -> str:
        return {"A": self.m.team_a, "B": self.m.team_b}.get(team, self.m.team_none)

    def _names(self, session: GuildSession, user_ids, *, plain: bool = False) -> str:
        if not user_ids:
            return self.m.status_none
        if plain:
            return "・".join(session.display_name(u) for u in user_ids)
        return "・".join(safe_name(session.display_name(u)) for u in user_ids)

    def _history_teams(self, session: GuildSession, number: int, *, plain: bool = False) -> str:
        record = session.roulette.state.history[number - 1]
        sep = " vs " if plain else " ／ "
        return sep.join(
            (f"{t.label}: " if not plain else "") + self._names(session, t.players, plain=plain)
            for t in record.result.teams
        )

    def _history_choice(self, session: GuildSession, number: int) -> str:
        return self.m.history_choice.format(
            number=number, teams=self._history_teams(session, number, plain=True)
        )

    def _history_entry(self, session: GuildSession, number: int) -> str:
        record = session.roulette.state.history[number - 1]
        return self.m.history_entry.format(
            number=number,
            time=discord.utils.format_dt(datetime.fromisoformat(record.drawn_at), "f"),
            teams=self._history_teams(session, number),
        )

    async def _participant_or_reply(
        self, interaction: discord.Interaction, session: GuildSession, user_id: str
    ) -> bool:
        if session.is_participant(user_id):
            return True
        await reply(interaction, self.m.participant_not_found)
        return False

    # ── コマンド一覧 (誰でも) ──────────────────────────────────────────────────

    @app_commands.command(name="コマンド一覧", description="使えるコマンドの一覧を表示します")
    async def show_help(self, interaction: discord.Interaction):
        guild_id = ensure_allowed_guild(interaction)
        show_operator = await can_operate(interaction)
        ids = self.bot.command_ids.get(guild_id, {})

        everyone: List[str] = []
        operator: List[str] = []
        for group in self.bot.tree.get_commands(guild=discord.Object(id=guild_id)):
            if not isinstance(group, app_commands.Group):
                continue
            for command in group.commands:
                if not isinstance(command, app_commands.Command):
                    continue
                line = self.m.help_entry.format(
                    command=self._command_link(ids, group.name, command.name),
                    description=command.description.removesuffix(" (操作者)"),
                )
                (operator if is_operator_only(command) else everyone).append(line)

        lines = [self.m.help_everyone, *everyone, ""]
        if show_operator:
            lines += [self.m.help_operator, *operator]
        else:
            lines.append(self.m.help_operator_hidden)
        await reply(interaction, embeds=list_embeds(self.m.help_title, lines, ""))

    @app_commands.command(name="マニュアル", description="操作方法のマニュアルを表示します")
    async def show_manual(self, interaction: discord.Interaction):
        guild_id = ensure_allowed_guild(interaction)
        ids = self.bot.command_ids.get(guild_id, {})
        m = self.m
        embed = discord.Embed(title=m.manual_title, color=EMBED_COLOR)
        sections = [f"## {m.manual_everyone_title}\n{m.manual_everyone}"]
        if await can_operate(interaction):
            sections.append(f"## {m.manual_operator_title}\n{m.manual_operator}")
        sections.append(m.manual_footer)
        embed.description = self._link_commands("\n\n".join(sections), ids)
        await reply(interaction, embed=embed)

    # 文面中の {/グループ サブコマンド} を探す
    COMMAND_TOKEN = re.compile(r"\{/([^\s{}]+) ([^\s{}]+)\}")

    @staticmethod
    def _command_link(ids: dict[str, int], group: str, command: str) -> str:
        """登録 ID が分かれば、押すと入力欄に入るリンクにする。分からなければコード表記。"""
        return f"</{group} {command}:{ids[group]}>" if group in ids else f"`/{group} {command}`"

    def _link_commands(self, text: str, ids: dict[str, int]) -> str:
        return self.COMMAND_TOKEN.sub(lambda mt: self._command_link(ids, mt[1], mt[2]), text)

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
        st = session.roulette.state
        lines = [
            f"{i}. {mention(uid)} ({safe_name(session.display_name(uid))}) — "
            + self.m.participant_stats.format(
                count=st.participation_counts.get(uid, 0), miss=st.miss_counts.get(uid, 0)
            )
            for i, uid in enumerate(ids, 1)
        ]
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

    @app_commands.command(name="操作者申請", description="操作者になることを申請します。操作者かオーナーが承認すると操作者になります")
    async def request_operator(self, interaction: discord.Interaction):
        uid = interaction.user.id
        if self.bot.is_bot_owner(uid):
            await reply(interaction, self.m.op_request_owner)
            return
        session = await self._session(interaction)
        if session.is_operator(uid):
            await reply(interaction, self.m.op_request_already)
            return
        async with session.transaction():
            session.remember_name(uid, interaction.user.display_name)
        # チャンネルに出して、操作者かオーナーに判断してもらう (誰にもメンションしない)
        await interaction.response.send_message(
            self.m.op_request_posted.format(user=mention(uid)),
            view=request_view(self.bot, uid),
            allowed_mentions=NO_MENTIONS,
        )

    @app_commands.command(name="操作者譲渡", description="自分の操作者を、指名した人に引き継ぎます。相手が引き受けると移ります (操作者)")
    @app_commands.rename(member="メンバー")
    @app_commands.describe(member="引き継ぐ相手")
    @operator_only()
    async def transfer_operator(self, interaction: discord.Interaction, member: discord.Member):
        uid = interaction.user.id
        session = await self._session(interaction)
        to = mention(member.id)
        if not session.is_operator(uid):
            # ここに来るのは、登録されていないオーナーだけ
            await reply(interaction, self.m.op_transfer_owner)
            return
        if member.id == uid:
            await reply(interaction, self.m.op_transfer_self)
            return
        if member.bot:
            await reply(interaction, self.m.bots_cannot_join)
            return
        if self.bot.is_bot_owner(member.id):
            await reply(interaction, self.m.operator_is_owner.format(user=to))
            return
        if session.is_operator(member.id):
            await reply(interaction, self.m.operator_already.format(user=to))
            return
        # 指名された人だけにメンションを届ける
        await interaction.response.send_message(
            self.m.op_transfer_offer.format(to=to, from_=mention(uid)),
            view=transfer_view(self.bot, uid, member.id),
            allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, replied_user=False, users=[discord.Object(id=member.id)]),
        )

    @app_commands.command(name="操作者一覧", description="今 bot を操作できる人 (オーナーと操作者) を表示します")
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

    # ── 強制・除外 (操作者) ────────────────────────────────────────────────────

    @app_commands.command(name="強制", description="次の抽選で必ず選ぶ人を指定します (操作者)")
    @app_commands.rename(user_id="参加者", team="チーム")
    @app_commands.describe(user_id="必ず選ぶ参加者", team="入れるチーム (省略すると空いている方)")
    @app_commands.choices(team=[
        app_commands.Choice(name="チームA", value="A"),
        app_commands.Choice(name="チームB", value="B"),
        app_commands.Choice(name="指定なし", value="none"),
    ])
    @app_commands.autocomplete(user_id=participant_autocomplete)
    @operator_only()
    async def force(self, interaction: discord.Interaction, user_id: str, team: str = "none"):
        session = await self._session(interaction)
        if not await self._participant_or_reply(interaction, session, user_id):
            return
        engine = session.roulette
        async with session.transaction():
            st = engine.state
            forced = [p for p in st.forced_players if p != user_id] + [user_id]
            full = len(forced) > engine.forced_players_limit()
            if not full:
                teams = {**st.forced_player_teams, user_id: team}
                # 強制と除外は両立しないので、除外していたら外す
                engine.set_excluded_players([p for p in st.excluded_players if p != user_id])
                engine.set_forced_players(forced, teams)
                # チームの枠を超える指定は、抽選の時ではなく今エラーにする (変更は取り消される)
                engine.validate_forced_counts(DRAW_MODE)
        if full:
            await reply(interaction, self.m.forced_full.format(limit=engine.forced_players_limit()))
            return
        await reply(interaction, self.m.forced_added.format(
            user=mention(user_id), team=self._team_label(team)))

    @app_commands.command(name="強制解除", description="強制の指定を外します (操作者)")
    @app_commands.rename(user_id="参加者")
    @app_commands.describe(user_id="強制を外す参加者")
    @app_commands.autocomplete(user_id=forced_autocomplete)
    @operator_only()
    async def unforce(self, interaction: discord.Interaction, user_id: str):
        session = await self._session(interaction)
        engine = session.roulette
        async with session.transaction():
            st = engine.state
            found = user_id in st.forced_players
            if found:
                engine.set_forced_players(
                    [p for p in st.forced_players if p != user_id], st.forced_player_teams)
        await reply(interaction, self.m.forced_removed.format(user=mention(user_id))
                    if found else self.m.forced_not_found)

    @app_commands.command(name="除外", description="参加者を抽選の対象から外します (操作者)")
    @app_commands.rename(user_id="参加者")
    @app_commands.describe(user_id="対象から外す参加者")
    @app_commands.autocomplete(user_id=participant_autocomplete)
    @operator_only()
    async def exclude(self, interaction: discord.Interaction, user_id: str):
        session = await self._session(interaction)
        if not await self._participant_or_reply(interaction, session, user_id):
            return
        engine = session.roulette
        async with session.transaction():
            st = engine.state
            if user_id in st.forced_players:
                engine.set_forced_players(
                    [p for p in st.forced_players if p != user_id], st.forced_player_teams)
            engine.set_excluded_players([*st.excluded_players, user_id])
        await reply(interaction, self.m.excluded_added.format(user=mention(user_id)))

    @app_commands.command(name="除外解除", description="除外を解除して、抽選の対象に戻します (操作者)")
    @app_commands.rename(user_id="参加者")
    @app_commands.describe(user_id="対象に戻す参加者")
    @app_commands.autocomplete(user_id=excluded_autocomplete)
    @operator_only()
    async def unexclude(self, interaction: discord.Interaction, user_id: str):
        session = await self._session(interaction)
        engine = session.roulette
        async with session.transaction():
            st = engine.state
            found = user_id in st.excluded_players
            if found:
                engine.set_excluded_players([p for p in st.excluded_players if p != user_id])
        await reply(interaction, self.m.excluded_removed.format(user=mention(user_id))
                    if found else self.m.excluded_not_found)

    # ── 設定・状態 (操作者) ────────────────────────────────────────────────────

    @app_commands.command(name="設定", description="ミス閾値と自動強制を変更します。省略すると今の設定を表示します (操作者)")
    @app_commands.rename(miss_threshold="ミス閾値", auto_force="自動強制")
    @app_commands.describe(
        miss_threshold="この回数だけ連続で落選したら、次は必ず選ぶ (1〜20)",
        auto_force="参加回数が少ない人を優先して選ぶ",
    )
    @operator_only()
    async def draw_settings(
        self,
        interaction: discord.Interaction,
        miss_threshold: app_commands.Range[int, 1, 20] | None = None,
        auto_force: bool | None = None,
    ):
        session = await self._session(interaction)
        changed = miss_threshold is not None or auto_force is not None
        if changed:
            st = session.roulette.state
            async with session.transaction():
                session.roulette.set_draw_settings(
                    st.miss_threshold if miss_threshold is None else miss_threshold,
                    st.enable_auto_force if auto_force is None else auto_force,
                )
        await reply(
            interaction,
            self.m.settings_updated if changed else None,
            embed=self._status_embed(session),
        )

    @app_commands.command(name="状態", description="設定・強制・除外など、今の抽選の状態を表示します (操作者)")
    @operator_only()
    async def status(self, interaction: discord.Interaction):
        session = await self._session(interaction)
        await reply(interaction, embed=self._status_embed(session))

    def _status_embed(self, session: GuildSession) -> discord.Embed:
        m, engine = self.m, session.roulette
        st = engine.state
        embed = discord.Embed(title=m.status_title, color=EMBED_COLOR)
        embed.add_field(
            name=m.status_participants,
            value=m.status_participants_value.format(count=len(st.participants), draws=len(st.history)),
            inline=False,
        )
        embed.add_field(
            name=m.status_miss_threshold,
            value=m.status_miss_threshold_value.format(value=st.miss_threshold),
            inline=False,
        )
        embed.add_field(
            name=m.status_auto_force,
            value=m.status_auto_force_value_on.format(gap=engine.auto_force_median_gap)
            if st.enable_auto_force else m.status_auto_force_value_off,
            inline=False,
        )
        forced = [
            f"{safe_name(session.display_name(p))} ({self._team_label(st.forced_player_teams.get(p, 'none'))})"
            for p in st.forced_players
        ]
        embed.add_field(name=m.status_forced, value=truncate("\n".join(forced) or m.status_none, 1024))
        embed.add_field(name=m.status_excluded,
                        value=truncate(self._names(session, st.excluded_players), 1024))
        if st.enable_auto_force:
            embed.add_field(name=m.status_auto_candidates,
                            value=truncate(self._names(session, st.auto_forced_players), 1024))
        return embed

    # ── 履歴 (操作者) ──────────────────────────────────────────────────────────

    HISTORY_SHOW_LIMIT = 20

    @app_commands.command(name="履歴", description="今の開催の抽選履歴を表示します (操作者)")
    @operator_only()
    async def history(self, interaction: discord.Interaction):
        session = await self._session(interaction)
        total = len(session.roulette.state.history)
        numbers = range(total, max(0, total - self.HISTORY_SHOW_LIMIT), -1)
        await reply(interaction, embeds=list_embeds(
            self.m.history_title.format(limit=self.HISTORY_SHOW_LIMIT),
            [self._history_entry(session, n) for n in numbers],
            self.m.history_empty,
        ))

    @app_commands.command(name="履歴削除", description="抽選結果を1件削除し、集計を計算し直します (操作者)")
    @app_commands.rename(round_id="抽選結果")
    @app_commands.describe(round_id="削除する抽選結果")
    @app_commands.autocomplete(round_id=history_autocomplete)
    @operator_only()
    async def delete_history(self, interaction: discord.Interaction, round_id: str):
        session = await self._session(interaction)
        ids = [r.round_id for r in session.roulette.state.history]
        if round_id not in ids:
            await reply(interaction, self.m.core_error("指定した抽選結果が見つかりません"))
            return
        entry = self._history_entry(session, ids.index(round_id) + 1)

        async def confirmed(button_interaction: discord.Interaction) -> None:
            async with session.transaction():
                session.ensure_not_busy()
                session.roulette.delete_history(round_id)
            await button_interaction.response.edit_message(content=self.m.history_deleted, view=None)

        view = ConfirmView(
            self.bot,
            interaction.user.id,
            confirm_label=self.m.history_delete_button,
            cancel_label=self.m.history_delete_cancel_button,
            cancelled_text=self.m.history_delete_cancelled,
            on_confirm=confirmed,
        )
        await reply(interaction, self.m.history_delete_confirm.format(entry=entry), view=view)
        view.origin = interaction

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
