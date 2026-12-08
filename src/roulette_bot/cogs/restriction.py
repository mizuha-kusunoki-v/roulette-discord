"""/縛り コマンド (縛りルーレット)。"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, List

import discord
from discord import app_commands
from discord.ext import commands

from roulette_core import RestrictionItem

from ..checks import ensure_allowed_guild, operator_only
from ..draw_display import RESULT_COLOR, safe_name
from ..session import GuildSession
from ..ui import EMBED_COLOR, NO_MENTIONS, list_embeds, reply, truncate
from .roulette import REVEAL_INTERVAL

if TYPE_CHECKING:
    from ..bot import RouletteBot

log = logging.getLogger(__name__)

ITEM_LIMIT = 100
# 演出で、結果の前に流す候補の数
TEASE_COUNT = 3


class RestrictionCog(commands.GroupCog, group_name="縛り", group_description="縛りルーレット"):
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

    async def item_autocomplete(self, interaction: discord.Interaction, current: str):
        session = await self._session(interaction)
        current = current.strip().lower()
        choices: List[app_commands.Choice[str]] = []
        for item in session.restriction.state.items:
            if current and current not in item.name.lower():
                continue
            choices.append(app_commands.Choice(name=truncate(item.name, 100), value=item.id))
            if len(choices) >= 25:
                break
        return choices

    # ── 抽選 ───────────────────────────────────────────────────────────────────

    @app_commands.command(name="抽選", description="縛りを1つ抽選します (操作者)")
    @app_commands.rename(target="対象")
    @app_commands.describe(target="縛りをかける相手 (例: チームA、全員)。省略可")
    @operator_only()
    async def spin(
        self, interaction: discord.Interaction, target: app_commands.Range[str, 1, 100] | None = None
    ):
        session = await self._session(interaction)
        async with session.exclusive():
            # 結果を出した時点で記録する (配信版の presentation_complete に相当)
            async with session.transaction():
                item = session.restriction.spin_and_record((target or "").strip())
            st = session.restriction.state
            teaser = [n for n in st.spin_order if n != item.name][:TEASE_COUNT]

            await interaction.response.send_message(
                embed=self._spinning_embed(teaser[0] if teaser else "…"),
                allowed_mentions=NO_MENTIONS,
            )
            final = self._result_embed(item, st.target)
            try:
                for name in teaser[1:]:
                    await asyncio.sleep(self.reveal_interval)
                    await interaction.edit_original_response(embed=self._spinning_embed(name))
                await asyncio.sleep(self.reveal_interval)
                await interaction.edit_original_response(embed=final)
            except discord.HTTPException:
                log.warning("縛りの演出に失敗しました", exc_info=True)
                await interaction.followup.send(embed=final, allowed_mentions=NO_MENTIONS)

    def _spinning_embed(self, name: str) -> discord.Embed:
        return discord.Embed(
            title=self.m.restriction_spinning_title,
            description=f"**{safe_name(name)}**",
            color=EMBED_COLOR,
        )

    def _result_embed(self, item: RestrictionItem, target: str) -> discord.Embed:
        embed = discord.Embed(
            title=self.m.restriction_result_title,
            description=f"## {safe_name(item.name)}",
            color=RESULT_COLOR,
        )
        if item.description:
            embed.add_field(name=self.m.restriction_description_label,
                            value=truncate(safe_name(item.description), 1024), inline=False)
        if target:
            embed.add_field(name=self.m.restriction_target_label,
                            value=truncate(safe_name(target), 1024), inline=False)
        embed.set_footer(text=self.m.restriction_footer.format(count=item.use_count))
        return embed

    # ── 項目の管理 ─────────────────────────────────────────────────────────────

    @app_commands.command(name="追加", description="縛りを追加します (操作者)")
    @app_commands.rename(name="名前", description="内容", weight="重み")
    @app_commands.describe(
        name="縛りの名前",
        description="縛りの詳しい内容 (省略可)",
        weight="出やすさ 1〜5 (大きいほど出やすい。省略すると 1)",
    )
    @operator_only()
    async def add(
        self,
        interaction: discord.Interaction,
        name: app_commands.Range[str, 1, 100],
        description: app_commands.Range[str, 0, 300] | None = None,
        weight: app_commands.Range[int, 1, 5] = 1,
    ):
        session = await self._session(interaction)
        engine = session.restriction
        key = name.strip().lower()
        result = None
        async with session.transaction():
            if any(i.name.lower() == key for i in engine.state.items):
                result = self.m.restriction_duplicate
            elif len(engine.state.items) >= ITEM_LIMIT:
                result = self.m.restriction_too_many
            else:
                item = engine.add_item(name, description or "", weight)
        if result:
            await reply(interaction, result.format(name=safe_name(name.strip()), limit=ITEM_LIMIT))
            return
        await reply(interaction, self.m.restriction_added.format(
            name=safe_name(item.name), weight=item.weight))

    @app_commands.command(name="削除", description="縛りを削除します (操作者)")
    @app_commands.rename(item_id="縛り")
    @app_commands.describe(item_id="削除する縛り")
    @app_commands.autocomplete(item_id=item_autocomplete)
    @operator_only()
    async def remove(self, interaction: discord.Interaction, item_id: str):
        session = await self._session(interaction)
        async with session.transaction():
            item = session.restriction.remove_item(item_id)
        if item is None:
            await reply(interaction, self.m.restriction_not_found)
            return
        await reply(interaction, self.m.restriction_removed.format(name=safe_name(item.name)))

    @app_commands.command(name="一覧", description="縛りの一覧を表示します (操作者)")
    @operator_only()
    async def list_items(self, interaction: discord.Interaction):
        session = await self._session(interaction)
        st = session.restriction.state
        lines = [
            self.m.restriction_list_header.format(exclude=st.exclude_recent_count)
            if st.exclude_recent_count else self.m.restriction_list_header_none,
            "",
        ]
        for index, item in enumerate(st.items, 1):
            lines.append(self.m.restriction_list_entry.format(
                index=index,
                name=safe_name(item.name),
                weight=item.weight,
                count=item.use_count,
                disabled="" if item.enabled else self.m.restriction_disabled_mark,
            ))
            if item.description:
                lines.append(f"　{truncate(safe_name(item.description), 200)}")
        await reply(interaction, embeds=list_embeds(
            self.m.restriction_list_title.format(count=len(st.items)),
            lines if st.items else [],
            self.m.restriction_list_empty,
        ))

    @app_commands.command(name="除外回数", description="直近何回に出た縛りを抽選から外すかを決めます (操作者)")
    @app_commands.rename(count="回数")
    @app_commands.describe(count="直近この回数に出た縛りを外す (0 で外さない)")
    @operator_only()
    async def exclude_recent(self, interaction: discord.Interaction, count: app_commands.Range[int, 0, 20]):
        session = await self._session(interaction)
        async with session.transaction():
            session.restriction.set_exclude_recent(count)
        await reply(interaction, self.m.restriction_exclude_set.format(count=count)
                    if count else self.m.restriction_exclude_off)
