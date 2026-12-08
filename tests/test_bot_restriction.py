import asyncio

import pytest
from test_bot_control import call
from test_bot_handlers import GUILD, OWNER, env, interaction  # noqa: F401  (env は fixture)

from roulette_bot.cogs.restriction import ITEM_LIMIT, RestrictionCog
from roulette_bot.session import SessionBusy
from roulette_core import RouletteError


@pytest.fixture
def renv(env):
    loop, bot, _ = env
    cog = RestrictionCog(bot, reveal_interval=0)
    session = loop.run_until_complete(bot.sessions.get(GUILD))
    return loop, bot, cog, session


def test_add_list_remove(renv):
    loop, bot, cog, session = renv
    it = call(loop, bot, cog.add, "  縛りA ", "説明です", 3)
    assert it.log[0][1] == "縛り「縛りA」を追加しました (重み 3)。"
    call(loop, bot, cog.add, "縛りB")
    it = call(loop, bot, cog.add, "縛りa")  # 大文字小文字を区別しない重複チェック
    assert it.log[0][1] == "縛り「縛りa」はすでにあります。"

    items = session.restriction.state.items
    assert [(i.name, i.description, i.weight) for i in items] == [("縛りA", "説明です", 3), ("縛りB", "", 1)]

    it = call(loop, bot, cog.list_items)
    text = it.log[0][2]["embeds"][0].description
    assert "1. **縛りA** ・ 重み 3 ・ 0 回" in text and "説明です" in text
    assert bot.messages.restriction_list_header_none in text

    choices = loop.run_until_complete(cog.item_autocomplete(interaction(bot, OWNER), "b"))
    assert [c.name for c in choices] == ["縛りB"]

    it = call(loop, bot, cog.remove, choices[0].value)
    assert it.log[0][1] == "縛り「縛りB」を削除しました。"
    it = call(loop, bot, cog.remove, choices[0].value)
    assert it.log[0][1] == bot.messages.restriction_not_found


def test_item_limit(renv):
    loop, bot, cog, session = renv
    for i in range(ITEM_LIMIT):
        session.restriction.add_item(f"x{i}")
    it = call(loop, bot, cog.add, "over")
    assert it.log[0][1] == bot.messages.restriction_too_many.format(limit=ITEM_LIMIT)


def test_spin_records_and_shows_result(renv):
    loop, bot, cog, session = renv
    for name in ("A", "B", "C", "D", "E"):
        call(loop, bot, cog.add, name)

    it = call(loop, bot, cog.spin, "チームA")
    kinds = [k for k, _, _ in it.log]
    assert kinds == ["send", "edit_original", "edit_original", "edit_original"]
    assert it.log[0][2]["embed"].title == bot.messages.restriction_spinning_title
    final = it.log[-1][2]["embed"]
    assert final.title == bot.messages.restriction_result_title

    st = session.restriction.state
    picked = st.result
    assert final.description == f"## {picked.name}"
    assert {f.name: f.value for f in final.fields}["対象"] == "チームA"
    # 結果を出した時点で記録される
    assert st.history == [picked.id]
    assert next(i for i in st.items if i.id == picked.id).use_count == 1
    assert final.footer.text == "この開催で 1 回目"
    # 演出の途中に出す名前は、結果とは別の候補
    teased = [e[2]["embed"].description for e in it.log[:-1]]
    assert f"**{picked.name}**" not in teased
    assert session.busy is False


def test_recent_exclusion_through_commands(renv):
    loop, bot, cog, session = renv
    for name in ("A", "B", "C"):
        call(loop, bot, cog.add, name)
    it = call(loop, bot, cog.exclude_recent, 2)
    assert it.log[0][1] == bot.messages.restriction_exclude_set.format(count=2)
    for _ in range(12):
        call(loop, bot, cog.spin)
    history = session.restriction.state.history
    # 3件で直近2回を外すので、3回ごとに全部が1回ずつ出る
    for i in range(2, len(history)):
        assert len(set(history[i - 2:i + 1])) == 3
    it = call(loop, bot, cog.exclude_recent, 0)
    assert it.log[0][1] == bot.messages.restriction_exclude_off


def test_spin_without_items(renv):
    loop, bot, cog, session = renv
    with pytest.raises(RouletteError) as exc:
        call(loop, bot, cog.spin)
    assert bot.messages.core_error(exc.value.message).startswith("抽選できる縛りがありません")
    assert session.busy is False


def test_spin_blocked_while_team_draw_runs(renv):
    loop, bot, cog, session = renv
    call(loop, bot, cog.add, "A")
    session.busy = True
    with pytest.raises(SessionBusy):
        call(loop, bot, cog.spin)
    session.busy = False
    assert session.restriction.state.history == []


def test_target_text_is_escaped(renv):
    loop, bot, cog, session = renv
    call(loop, bot, cog.add, "A")
    it = call(loop, bot, cog.spin, "@everyone *全員*")
    target = {f.name: f.value for f in it.log[-1][2]["embed"].fields}["対象"]
    assert "@everyone" not in target and "\\*全員\\*" in target


def test_restriction_survives_restart(renv, tmp_path):
    loop, bot, cog, session = renv
    call(loop, bot, cog.add, "A", None, 2)
    call(loop, bot, cog.exclude_recent, 1)
    call(loop, bot, cog.spin)

    from roulette_bot.session import SessionManager

    async def reload():
        return await SessionManager(bot.store, participant_limit=200).get(GUILD)

    again = loop.run_until_complete(reload())
    st = again.restriction.state
    assert [(i.name, i.weight, i.use_count) for i in st.items] == [("A", 2, 1)]
    assert st.exclude_recent_count == 1 and len(st.history) == 1


def test_new_session_keeps_items(renv):
    loop, bot, cog, session = renv
    call(loop, bot, cog.add, "A")
    call(loop, bot, cog.spin)
    loop.run_until_complete(asyncio.sleep(0))

    async def renew():
        async with session.transaction():
            session.new_session()

    loop.run_until_complete(renew())
    st = session.restriction.state
    assert [i.name for i in st.items] == ["A"] and st.items[0].use_count == 0 and st.history == []
