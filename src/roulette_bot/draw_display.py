"""抽選結果の埋め込みと、選ばれた人へのメンション。"""

from __future__ import annotations

from typing import Collection, Iterable, List

import discord

from roulette_core import RouletteResult

from .messages import Messages
from .session import GuildSession
from .ui import EMBED_COLOR

RESULT_COLOR = discord.Color.from_rgb(0xF5, 0xA6, 0x23)


def safe_name(name: str) -> str:
    """表示名に含まれるマークダウンとメンション記法を無効にする。"""
    return discord.utils.escape_mentions(discord.utils.escape_markdown(name))


def player_line(
    session: GuildSession, m: Messages, user_id: str, reason: str | None
) -> str:
    line = f"**{safe_name(session.display_name(user_id))}**"
    label = m.reason_labels.get(reason or "", "")
    if label:
        line += f"　`{label}`"
    return line


def draw_embed(
    session: GuildSession,
    m: Messages,
    result: RouletteResult,
    reasons: dict[str, str],
    revealed: Collection[str],
    *,
    number: int,
    participant_count: int,
) -> discord.Embed:
    """revealed に含まれる人だけ名前を出し、残りは伏せた埋め込みを作る。"""
    done = all(p in revealed for team in result.teams for p in team.players)
    embed = discord.Embed(
        title=m.draw_title_result if done else m.draw_title_spinning,
        color=RESULT_COLOR if done else EMBED_COLOR,
    )
    for team in result.teams:
        lines = [
            player_line(session, m, p, reasons.get(p)) if p in revealed else m.draw_pending_slot
            for p in team.players
        ]
        embed.add_field(name=team.label, value="\n".join(lines), inline=True)
    embed.set_footer(text=m.draw_footer.format(number=number, count=participant_count))
    return embed


def selected_mentions(m: Messages, user_ids: Iterable[str]) -> tuple[str, discord.AllowedMentions]:
    """選ばれた人だけを鳴らすメッセージ本文と、許可するメンションを返す。

    本文は数字の ID から作るので、表示名に @everyone などが入っていても影響しない。
    AllowedMentions でも、選ばれた人以外 (everyone・ロール・返信先) を鳴らさないよう指定する。
    """
    ids: List[int] = [int(u) for u in user_ids]
    content = m.draw_mention.format(mentions=" ".join(f"<@{u}>" for u in ids))
    allowed = discord.AllowedMentions(
        everyone=False,
        roles=False,
        replied_user=False,
        users=[discord.Object(id=u) for u in ids],
    )
    return content, allowed
