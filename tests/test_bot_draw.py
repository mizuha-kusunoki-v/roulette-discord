import asyncio

import pytest
from test_bot_handlers import GUILD, OWNER, env, interaction  # noqa: F401  (env は fixture)

from roulette_bot.session import SessionBusy
from roulette_core import RouletteError


def join_all(loop, bot, cog, people):
    for uid, name in people:
        loop.run_until_complete(cog.join.callback(cog, interaction(bot, uid, name)))


def fields(embed):
    return [(f.name, f.value) for f in embed.fields]


def test_draw_reveals_one_by_one_and_mentions_only_selected(env):
    loop, bot, cog = env
    join_all(loop, bot, cog, [(10 + i, f"user{i}") for i in range(6)])

    it = interaction(bot, OWNER)
    loop.run_until_complete(cog.draw.callback(cog, it))

    kinds = [k for k, _, _ in it.log]
    assert kinds == ["send", "edit_original", "edit_original", "edit_original", "edit_original", "followup"]

    first = it.log[0][2]["embed"]
    assert first.title == bot.messages.draw_title_spinning
    assert all(v == "？？？\n？？？" for _, v in fields(first))
    # 1回書き換えるごとに、伏せ字が1つずつ減る
    hidden = [sum(v.count("？？？") for _, v in fields(e[2]["embed"])) for e in it.log[:5]]
    assert hidden == [4, 3, 2, 1, 0]
    final = it.log[4][2]["embed"]
    assert final.title == bot.messages.draw_title_result
    assert [n for n, _ in fields(final)] == ["チームA", "チームB"]

    session = loop.run_until_complete(bot.sessions.get(GUILD))
    selected = session.roulette.state.last_players
    assert len(selected) == 4 and session.roulette.state.phase == "result"
    assert session.busy is False

    _, content, kw = it.log[5]
    assert content == "選ばれた人: " + " ".join(f"<@{u}>" for u in selected)
    allowed = kw["allowed_mentions"]
    assert allowed.everyone is False and allowed.roles is False and allowed.replied_user is False
    assert sorted(o.id for o in allowed.users) == sorted(int(u) for u in selected)


def test_draw_without_mentions(env):
    loop, bot, cog = env
    object.__setattr__(bot.settings, "mention_selected", False)
    join_all(loop, bot, cog, [(10 + i, f"u{i}") for i in range(4)])
    it = interaction(bot, OWNER)
    loop.run_until_complete(cog.draw.callback(cog, it))
    assert "followup" not in [k for k, _, _ in it.log]
    # どの書き換えでもメンションは許可しない
    assert it.log[0][2]["allowed_mentions"].users is False


def test_names_are_escaped_in_result(env):
    loop, bot, cog = env
    join_all(loop, bot, cog, [(10, "@everyone"), (11, "**bold**"), (12, "c"), (13, "d")])
    it = interaction(bot, OWNER)
    loop.run_until_complete(cog.draw.callback(cog, it))
    text = "\n".join(v for _, v in fields(it.log[4][2]["embed"]))
    assert "@everyone" not in text.replace("@​everyone", "")
    assert "\\*\\*bold\\*\\*" in text
    # メンションの本文は ID だけで作る
    assert "everyone" not in it.log[5][1]


def test_not_enough_participants_releases_busy(env):
    loop, bot, cog = env
    join_all(loop, bot, cog, [(10, "a"), (11, "b"), (12, "c")])
    with pytest.raises(RouletteError):
        loop.run_until_complete(cog.draw.callback(cog, interaction(bot, OWNER)))
    session = loop.run_until_complete(bot.sessions.get(GUILD))
    assert session.busy is False and session.roulette.state.history == []


def test_concurrent_draws_are_blocked(env):
    loop, bot, cog = env
    cog.reveal_interval = 0.01
    join_all(loop, bot, cog, [(10 + i, f"u{i}") for i in range(8)])

    async def both():
        return await asyncio.gather(
            cog.draw.callback(cog, interaction(bot, OWNER)),
            cog.draw.callback(cog, interaction(bot, OWNER)),
            return_exceptions=True,
        )

    results = loop.run_until_complete(both())
    assert sum(isinstance(r, SessionBusy) for r in results) == 1
    session = loop.run_until_complete(bot.sessions.get(GUILD))
    assert len(session.roulette.state.history) == 1


def test_new_session_blocked_while_drawing(env):
    loop, bot, cog = env
    session = loop.run_until_complete(bot.sessions.get(GUILD))
    it = interaction(bot, OWNER)
    loop.run_until_complete(cog.new_session.callback(cog, it))
    view = it.log[0][2]["view"]
    session.busy = True
    with pytest.raises(SessionBusy):
        loop.run_until_complete(view.confirm_button.callback(interaction(bot, OWNER)))
    session.busy = False


def test_busy_error_message(env):
    loop, bot, cog = env
    it = interaction(bot, OWNER)
    loop.run_until_complete(bot.report_error(it, SessionBusy()))
    assert it.log[0][1] == bot.messages.busy_drawing
