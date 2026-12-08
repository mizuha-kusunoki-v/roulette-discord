"""返信と埋め込みの共通処理。"""

from __future__ import annotations

from typing import Iterable, List

import discord

# 返信ではどんなメンションも鳴らさない。鳴らすときは呼び出し側で明示する。
NO_MENTIONS = discord.AllowedMentions.none()

EMBED_COLOR = discord.Color.from_rgb(0x5B, 0x8D, 0xEF)
EMBED_DESC_LIMIT = 4000
MESSAGE_EMBED_TOTAL_LIMIT = 5800


def mention(user_id: int | str) -> str:
    """埋め込み内のメンション表記。埋め込みの中ではメンションは鳴らない。"""
    return f"<@{int(user_id)}>"


async def reply(
    interaction: discord.Interaction,
    content: str | None = None,
    *,
    embed: discord.Embed | None = None,
    embeds: List[discord.Embed] | None = None,
    view: discord.ui.View | None = None,
    ephemeral: bool = True,
    allowed_mentions: discord.AllowedMentions = NO_MENTIONS,
) -> None:
    """応答済みかどうかに関係なく返信する。"""
    kwargs: dict = {"content": content, "ephemeral": ephemeral, "allowed_mentions": allowed_mentions}
    if embed is not None:
        kwargs["embed"] = embed
    if embeds is not None:
        kwargs["embeds"] = embeds
    if view is not None:
        kwargs["view"] = view
    if interaction.response.is_done():
        await interaction.followup.send(**kwargs)
    else:
        await interaction.response.send_message(**kwargs)


def list_embeds(title: str, lines: Iterable[str], empty_text: str) -> List[discord.Embed]:
    """行のリストを、文字数の上限に収まるように複数の埋め込みに分ける。

    1 メッセージの埋め込みの合計文字数の上限を超える分は、末尾に「ほか N 件」とまとめる。
    """
    lines = list(lines)
    if not lines:
        return [discord.Embed(title=title, description=empty_text, color=EMBED_COLOR)]

    embeds: List[discord.Embed] = []
    chunk: List[str] = []
    size = total = 0
    shown = 0
    for line in lines:
        if total + len(line) + 1 > MESSAGE_EMBED_TOTAL_LIMIT - len(title) - 20:
            break
        if size + len(line) + 1 > EMBED_DESC_LIMIT:
            embeds.append(discord.Embed(description="\n".join(chunk), color=EMBED_COLOR))
            chunk, size = [], 0
        chunk.append(line)
        size += len(line) + 1
        total += len(line) + 1
        shown += 1
    rest = len(lines) - shown
    if rest:
        chunk.append(f"…ほか {rest} 件")
    embeds.append(discord.Embed(description="\n".join(chunk), color=EMBED_COLOR))
    embeds[0].title = title
    return embeds[:10]


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"
