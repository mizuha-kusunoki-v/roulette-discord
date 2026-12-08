import pytest
from test_bot_draw import join_all
from test_bot_handlers import GUILD, OWNER, env, interaction  # noqa: F401  (env は fixture)

from roulette_bot.session import SessionBusy
from roulette_core import RouletteError

PEOPLE = [(10 + i, f"user{i}") for i in range(8)]


def setup(env):
    loop, bot, cog = env
    join_all(loop, bot, cog, PEOPLE)
    session = loop.run_until_complete(bot.sessions.get(GUILD))
    return loop, bot, cog, session


def call(loop, bot, command, *args, **kwargs):
    it = interaction(bot, OWNER)
    loop.run_until_complete(command.callback(command.binding, it, *args, **kwargs))
    return it


def draw(loop, bot, cog):
    return call(loop, bot, cog.draw)


def test_force_with_team_is_used_in_draw(env):
    loop, bot, cog, session = setup(env)
    it = call(loop, bot, cog.force, "17", "B")
    assert "<@17>" in it.log[0][1] and "チームB" in it.log[0][1]

    draw(loop, bot, cog)
    st = session.roulette.state
    assert st.result.teams[1].players[0] == "17"
    assert st.last_selection_reasons["17"] == "manual_check"
    # 強制は次の抽選にも残る (配信版と同じ)
    assert st.forced_players == ["17"]


def test_force_team_overflow_is_rejected_and_rolled_back(env):
    loop, bot, cog, session = setup(env)
    call(loop, bot, cog.force, "10", "A")
    call(loop, bot, cog.force, "11", "A")
    with pytest.raises(RouletteError) as exc:
        call(loop, bot, cog.force, "12", "A")
    assert exc.value.message == "チームAの強制人数（3人）が抽選枠（2人）を超えています"
    assert session.roulette.state.forced_players == ["10", "11"]


def test_force_limit_and_unknown_participant(env):
    loop, bot, cog, session = setup(env)
    for uid in ("10", "11", "12", "13"):
        call(loop, bot, cog.force, uid)
    it = call(loop, bot, cog.force, "14")
    assert it.log[0][1] == bot.messages.forced_full.format(limit=4)
    it = call(loop, bot, cog.force, "999")
    assert it.log[0][1] == bot.messages.participant_not_found
    # 同じ人を強制し直すとチームが変わる
    call(loop, bot, cog.force, "10", "B")
    assert session.roulette.state.forced_player_teams["10"] == "B"
    assert session.roulette.state.forced_players == ["11", "12", "13", "10"]


def test_force_and_exclude_are_exclusive(env):
    loop, bot, cog, session = setup(env)
    st = lambda: session.roulette.state  # noqa: E731
    call(loop, bot, cog.force, "10")
    call(loop, bot, cog.exclude, "10")
    assert st().forced_players == [] and st().excluded_players == ["10"]
    call(loop, bot, cog.force, "10")
    assert st().forced_players == ["10"] and st().excluded_players == []

    it = call(loop, bot, cog.unforce, "10")
    assert "<@10>" in it.log[0][1] and st().forced_players == []
    it = call(loop, bot, cog.unforce, "10")
    assert it.log[0][1] == bot.messages.forced_not_found

    call(loop, bot, cog.exclude, "11")
    for _ in range(5):
        draw(loop, bot, cog)
    assert all("11" not in r.selected for r in st().history)
    it = call(loop, bot, cog.unexclude, "11")
    assert "<@11>" in it.log[0][1] and st().excluded_players == []
    it = call(loop, bot, cog.unexclude, "11")
    assert it.log[0][1] == bot.messages.excluded_not_found


def test_settings_and_status(env):
    loop, bot, cog, session = setup(env)
    it = call(loop, bot, cog.draw_settings)
    assert it.log[0][1] is None  # 引数なしは表示だけ
    embed = it.log[0][2]["embed"]
    assert {f.name: f.value for f in embed.fields}["自動強制"] == "オフ"

    it = call(loop, bot, cog.draw_settings, miss_threshold=5)
    st = session.roulette.state
    assert (st.miss_threshold, st.enable_auto_force) == (5, False)
    assert it.log[0][1] == bot.messages.settings_updated

    call(loop, bot, cog.draw_settings, auto_force=True)
    assert (st.miss_threshold, st.enable_auto_force) == (5, True)

    call(loop, bot, cog.force, "12", "A")
    call(loop, bot, cog.exclude, "13")
    it = call(loop, bot, cog.status)
    fields = {f.name: f.value for f in it.log[0][2]["embed"].fields}
    assert fields["参加者"] == "8 人 ・ 抽選 0 回"
    assert fields["強制"] == "user2 (チームA)"
    assert fields["除外"] == "user3"
    assert "次回の自動強制の候補" in fields


def test_participant_list_shows_stats(env):
    loop, bot, cog, session = setup(env)
    draw(loop, bot, cog)
    it = call(loop, bot, cog.list_participants)
    text = it.log[0][2]["embeds"][0].description
    picked = session.roulette.state.last_players[0]
    not_picked = next(p for p in session.participants if p not in session.roulette.state.last_players)
    assert f"<@{picked}> ({session.display_name(picked)}) — 参加 1 回 ・ 連続落選 0 回" in text
    assert f"<@{not_picked}> ({session.display_name(not_picked)}) — 参加 0 回 ・ 連続落選 1 回" in text


def test_history_and_autocomplete(env):
    loop, bot, cog, session = setup(env)
    for _ in range(3):
        draw(loop, bot, cog)
    it = call(loop, bot, cog.history)
    text = it.log[0][2]["embeds"][0].description
    assert text.index("第 3 回") < text.index("第 2 回") < text.index("第 1 回")
    assert "<t:" in text  # Discord のタイムスタンプ (見る人の時刻で表示される)

    choices = loop.run_until_complete(cog.history_autocomplete(interaction(bot, OWNER), ""))
    history = session.roulette.state.history
    assert [c.value for c in choices] == [r.round_id for r in reversed(history)]
    assert choices[0].name.startswith("第 3 回: ")

    filtered = loop.run_until_complete(cog.history_autocomplete(interaction(bot, OWNER), "第 2"))
    assert [c.value for c in filtered] == [history[1].round_id]


def test_history_delete_recalculates(env):
    loop, bot, cog, session = setup(env)
    for _ in range(3):
        draw(loop, bot, cog)
    st = session.roulette.state
    target = st.history[1]
    expected_counts = {p: 0 for p in st.participants}
    for rec in (st.history[0], st.history[2]):
        for p in rec.selected:
            expected_counts[p] += 1

    it = call(loop, bot, cog.delete_history, target.round_id)
    assert "第 2 回" in it.log[0][1]
    view = it.log[0][2]["view"]

    session.busy = True
    with pytest.raises(SessionBusy):
        loop.run_until_complete(view.confirm_button.callback(interaction(bot, OWNER)))
    session.busy = False
    assert len(session.roulette.state.history) == 3

    btn = interaction(bot, OWNER)
    loop.run_until_complete(view.confirm_button.callback(btn))
    assert btn.log[0][1] == bot.messages.history_deleted
    st = session.roulette.state
    assert [r.round_id for r in st.history] != [] and target.round_id not in [r.round_id for r in st.history]
    assert st.participation_counts == expected_counts
    assert st.last_players == st.history[-1].selected

    it = call(loop, bot, cog.delete_history, "missing")
    assert it.log[0][1] == "指定した抽選結果が見つかりません"
