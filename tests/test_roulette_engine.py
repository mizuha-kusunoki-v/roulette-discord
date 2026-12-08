import random

import pytest
from helpers import ScriptedRng

from roulette_core import (
    NotFoundError,
    RouletteEngine,
    RouletteError,
    RouletteState,
    compute_team_pair_keys,
)


def make_engine(participants, rng=None, **kwargs) -> RouletteEngine:
    engine = RouletteEngine(rng=rng or ScriptedRng(), **kwargs)
    engine.set_participants(participants)
    return engine


def teams(engine: RouletteEngine):
    return [t.players for t in engine.state.result.teams]


# ── 選出の優先順位とチーム指定 ───────────────────────────────────────────────


def test_selection_priority_manual_miss_median_random():
    names = [f"p{i}" for i in range(1, 9)]
    e = make_engine(names)
    e.set_draw_settings(miss_threshold=3, enable_auto_force=True)
    e.state.participation_counts = {p: 3 for p in names} | {"p6": 0}
    e.state.miss_counts = {p: 0 for p in names} | {"p7": 3}
    e.set_forced_players(["p8"], {"p8": "B"})

    e.draw("standard_4")

    assert teams(e) == [["p7", "p6"], ["p8", "p1"]]
    assert e.state.last_selection_reasons == {
        "p7": "miss_3",
        "p6": "median_gap",
        "p8": "manual_check",
        "p1": "random",
    }


def test_team_specified_forced_take_their_team_and_unassigned_fill_the_rest():
    e = make_engine(list("abcdef"))
    e.set_forced_players(["x", "a", "b", "c"], {"b": "A", "c": "A"})  # x は不参加なので無視

    e.draw("standard_4")

    assert teams(e) == [["b", "c"], ["a", "d"]]
    assert e.state.last_selection_reasons["a"] == "manual_check"
    assert e.state.last_selection_reasons["d"] == "random"


def test_forced_team_b_overflow_error_message():
    e = make_engine(list("abcdef"))
    e.set_forced_players(["a", "b", "c"], {"a": "B", "b": "B", "c": "B"})
    with pytest.raises(RouletteError) as exc:
        e.draw("standard_4")
    assert exc.value.message == "チームBの強制人数（3人）が抽選枠（2人）を超えています"


def test_forced_total_overflow_error_message():
    e = make_engine(list("abcdef"))
    e.set_forced_players(list("abcd"))
    with pytest.raises(RouletteError) as exc:
        e.draw("standard_3")
    assert exc.value.message == "3人抽選では手動強制は3人以内にしてください（現在4人選択中）"


def test_forced_players_limited_to_four():
    e = make_engine(list("abcdef"))
    e.set_forced_players(list("abcdef"))
    assert e.state.forced_players == list("abcd")


def test_draw_mode_validation_messages():
    e = make_engine(list("abcdef"))
    with pytest.raises(RouletteError, match="single organizer mode supports only standard draws"):
        e.draw("hosts_vs_duo")
    e.set_organizer_config("double", ["h1"], [0])
    with pytest.raises(RouletteError, match="two organizers are required"):
        e.draw("hosts_vs_duo")
    with pytest.raises(RouletteError, match="double organizer mode supports only 2-player draws"):
        e.draw("standard_4")


def test_prev_round_players_only_used_as_fallback():
    e = make_engine(list("abcde"))
    e.state.last_players = ["a", "b"]
    e.draw("standard_4")
    assert teams(e) == [["c", "d"], ["e", "a"]]
    assert e.state.last_selection_reasons["a"] == "exception_prev_round"
    assert e.state.last_selection_reasons["e"] == "random"


def test_not_enough_participants():
    e = make_engine(list("abc"))
    with pytest.raises(RouletteError, match="not enough eligible participants"):
        e.draw("standard_4")


def test_excluded_players_are_never_selected():
    e = make_engine(list("abcde"))
    e.set_excluded_players(["a"])
    e.draw("standard_4")
    assert "a" not in e.state.last_players


def test_organizers_are_not_drawn():
    e = make_engine(list("abcdef"))
    e.set_organizer_config("single", ["a"], [0])
    e.draw("standard_3")
    assert teams(e) == [["a", "b"], ["c", "d"]]
    assert e.state.miss_counts["a"] == 0


# ── ミスカウントと自動強制の境界値 ───────────────────────────────────────────


@pytest.mark.parametrize("miss, picked", [(2, False), (3, True)])
def test_miss_threshold_boundary(miss, picked):
    e = make_engine(list("abcdef"))
    e.state.miss_counts["f"] = miss
    e.draw("standard_4")
    assert ("f" in e.state.last_players) is picked
    if picked:
        assert e.state.last_selection_reasons["f"] == "miss_3"


def test_miss_counts_update_after_draw():
    e = make_engine(list("abcdef"))
    e.draw("standard_4")
    assert e.state.miss_counts == {"a": 0, "b": 0, "c": 0, "d": 0, "e": 1, "f": 1}
    assert e.state.participation_counts == {"a": 1, "b": 1, "c": 1, "d": 1, "e": 0, "f": 0}


@pytest.mark.parametrize("count, included", [(1, True), (2, False)])
def test_auto_force_median_gap_boundary(count, included):
    # 中央値 3、閾値 = 3 - 2 = 1。参加回数 1 は対象、2 は対象外。
    names = list("abcdef")
    e = make_engine(names)
    e.set_draw_settings(3, True)
    e.state.participation_counts = {p: 3 for p in names} | {"f": count}
    assert (e.compute_auto_forced_players([]) == ["f"]) is included


def test_auto_force_disabled_returns_nothing():
    names = list("abcdef")
    e = make_engine(names)
    e.state.participation_counts = {p: 3 for p in names} | {"f": 0}
    assert e.compute_auto_forced_players([]) == []


def test_auto_force_max_per_draw_and_order():
    names = list("abcdefgh")
    e = make_engine(names)
    e.set_draw_settings(3, True)
    e.state.participation_counts = {p: 5 for p in names} | {"h": 0, "g": 1, "f": 0}
    # 回数の少ない順、同数は名前順。最大2人。
    assert e.compute_auto_forced_players([]) == ["f", "h"]


def test_auto_force_skips_miss_guaranteed_and_last_players():
    names = list("abcdefgh")
    e = make_engine(names)
    e.set_draw_settings(3, True)
    e.state.participation_counts = {p: 5 for p in names} | {"f": 0, "g": 0}
    e.state.miss_counts = {p: 0 for p in names} | {"f": 3}
    e.state.last_players = ["g"]
    assert e.compute_auto_forced_players([]) == []


def test_miss_threshold_must_be_positive():
    e = make_engine(list("abcd"))
    with pytest.raises(RouletteError, match="miss_threshold must be at least 1"):
        e.set_draw_settings(0, False)


# ── ペア重複のやり直し ───────────────────────────────────────────────────────


def _four_player_engine_with_one_previous_draw(rng):
    e = make_engine(list("abcd"), rng=rng)
    e.draw("standard_4")
    e.presentation_complete(e.state.round_id)
    rng.random_calls = 0
    return e


def test_new_matchup_does_not_roll_retry():
    rng = ScriptedRng([0.99])
    make_engine(list("abcd"), rng=rng).draw("standard_4")
    assert rng.random_calls == 0


def test_repeated_matchup_accepted_when_roll_succeeds():
    rng = ScriptedRng([0.1])
    e = _four_player_engine_with_one_previous_draw(rng)
    e.draw("standard_4")
    assert rng.random_calls == 1  # 1/(1+1)=0.5 > 0.1 なので1回で採用
    assert e.state.pair_counts == {"a|b": 2, "c|d": 2}


def test_repeated_matchup_forced_after_max_retries():
    rng = ScriptedRng([0.99])
    e = _four_player_engine_with_one_previous_draw(rng)
    e.draw("standard_4")
    assert rng.random_calls == 10  # 最後の試行 (11回目) は乱数を引かずに採用
    assert len(e.state.history) == 2


def test_team_pair_keys_ignore_player_order():
    from roulette_core import ResultTeam, RouletteResult

    r1 = RouletteResult(kind="standard_4", teams=[
        ResultTeam(label="A", players=["b", "a"]), ResultTeam(label="B", players=["c", "d"])])
    r2 = RouletteResult(kind="standard_4", teams=[
        ResultTeam(label="A", players=["d", "c"]), ResultTeam(label="B", players=["a", "b"])])
    assert compute_team_pair_keys(r1) == ["a|b", "c|d"]
    assert sorted(compute_team_pair_keys(r2)) == ["a|b", "c|d"]


def test_team_pair_keys_include_organizer_and_skip_solo_teams():
    from roulette_core import ResultTeam, RouletteResult

    r = RouletteResult(kind="standard_3", teams=[
        ResultTeam(label="A", players=["host", "x"]), ResultTeam(label="B", players=["y"])])
    assert compute_team_pair_keys(r) == ["host|x"]


def test_same_teammates_against_different_opponents_count_as_repeat():
    # チームの相手が変わっても、同じ2人が組んだら重複として数える
    rng = ScriptedRng([0.99])
    e = make_engine(list("abcdef"), rng=rng)
    e.set_excluded_players(["e", "f"])
    e.draw("standard_4")  # a|b vs c|d
    e.presentation_complete(e.state.round_id)
    e.set_excluded_players([])
    e.set_forced_players(["a", "b", "e", "f"], {"a": "A", "b": "A", "e": "B", "f": "B"})
    rng.random_calls = 0
    e.draw("standard_4")  # a|b vs e|f (全枠固定なので、やり直さない)
    assert teams(e) == [["a", "b"], ["e", "f"]]
    assert rng.random_calls == 0
    assert e.state.pair_counts == {"a|b": 2, "c|d": 1, "e|f": 1}


def test_all_slots_fixed_by_forced_teams_skips_retry():
    rng = ScriptedRng([0.99])
    e = _four_player_engine_with_one_previous_draw(rng)
    e.set_forced_players(list("abcd"), {"a": "A", "b": "A", "c": "B", "d": "B"})
    e.draw("standard_4")
    assert rng.random_calls == 0  # 重複しているが、全枠固定なので乱数を引かない
    assert e.state.pair_counts == {"a|b": 2, "c|d": 2}


def test_partially_fixed_forced_teams_still_retry():
    rng = ScriptedRng([0.99])
    e = _four_player_engine_with_one_previous_draw(rng)
    e.set_forced_players(["a", "b"], {"a": "A", "b": "A"})
    e.draw("standard_4")
    assert rng.random_calls == 10


def test_legacy_pair_count_keys_are_recomputed_on_load():
    e, _ = _three_draws()
    saved = e.state.model_copy(deep=True)
    saved.pair_counts = {"a|b||c|d": 1, "a|b||e|f": 1, "c|d||e|f": 1}
    loaded = RouletteEngine(RouletteState.model_validate_json(saved.model_dump_json()))
    assert loaded.state.pair_counts == {"a|b": 2, "c|d": 2, "e|f": 2}


def test_current_pair_count_keys_are_kept_on_load():
    state = RouletteState(pair_counts={"a|b": 5})
    assert RouletteEngine(state).state.pair_counts == {"a|b": 5}


# ── 履歴削除後の再計算 ───────────────────────────────────────────────────────


def _three_draws():
    e = make_engine(list("abcdef"))
    ids = []
    for _ in range(3):
        e.draw("standard_4")
        ids.append(e.state.round_id)
        e.presentation_complete(e.state.round_id)
    return e, ids


def test_three_draws_sequence():
    e, _ = _three_draws()
    assert [r.selected for r in e.state.history] == [
        list("abcd"), list("efab"), list("cdef"),
    ]


def test_delete_middle_history_recalculates():
    e, ids = _three_draws()
    e.delete_history(ids[1])

    s = e.state
    assert [r.round_id for r in s.history] == [ids[0], ids[2]]
    assert s.participation_counts == {"a": 1, "b": 1, "c": 2, "d": 2, "e": 1, "f": 1}
    assert s.miss_counts == {"a": 1, "b": 1, "c": 0, "d": 0, "e": 0, "f": 0}
    assert s.pair_counts == {"a|b": 1, "c|d": 2, "e|f": 1}
    assert s.last_players == list("cdef")
    assert s.prev_players == list("abcd")
    assert s.round_id == ids[2]
    assert s.phase == "result"
    assert s.spin_order == []


def test_delete_all_history_returns_to_idle():
    e, ids = _three_draws()
    for rid in ids:
        e.delete_history(rid)
    s = e.state
    assert s.history == [] and s.phase == "idle" and s.result is None
    assert s.last_players == [] and s.pair_counts == {}
    assert set(s.miss_counts.values()) == {0}


def test_delete_history_ignores_left_participants():
    e, ids = _three_draws()
    e.remove_participants(["a"])
    e.delete_history(ids[0])
    assert "a" not in e.state.participation_counts
    assert e.state.last_players == list("cdef")


def test_delete_history_errors():
    e = make_engine(list("abcd"))
    e.draw("standard_4")
    with pytest.raises(RouletteError, match="抽選演出中は削除できません"):
        e.delete_history(e.state.round_id)
    e.presentation_complete(e.state.round_id)
    with pytest.raises(NotFoundError, match="指定した抽選結果が見つかりません"):
        e.delete_history("missing")


# ── 参加者の操作・開催・保存 ─────────────────────────────────────────────────


def test_add_and_remove_participants():
    e = make_engine(["a"])
    assert e.add_participants([" b ", "a", "", "c"]) == ["b", "c"]
    assert e.remove_participants(["b", "zz"]) == ["b"]
    assert e.state.participants == ["a", "c"]


def test_participant_limit():
    e = make_engine([str(i) for i in range(10)], participant_limit=5)
    assert e.state.participants == ["0", "1", "2", "3", "4"]


def test_new_session_keeps_settings_and_clears_data():
    e = make_engine(list("abcdef"))
    e.set_draw_settings(5, True)
    e.set_organizer_config("single", ["h"], [0])
    e.set_forced_players(["a"])
    e.set_excluded_players(["b"])
    e.draw("standard_4")

    e.new_session()

    s = e.state
    assert (s.miss_threshold, s.enable_auto_force, s.organizers) == (5, True, ["h"])
    assert s.participants == [] and s.history == [] and s.pair_counts == {}
    assert s.forced_players == [] and s.excluded_players == [] and s.last_players == []


def test_state_json_round_trip():
    e = make_engine(list("abcdef"), rng=random.Random(1))
    e.draw("standard_4")
    restored = RouletteEngine(RouletteState.model_validate_json(e.state.model_dump_json()))
    assert restored.state == e.state


def test_seeded_rng_is_reproducible():
    def run(seed):
        e = make_engine(list("abcdefghij"), rng=random.Random(seed))
        out = []
        for _ in range(5):
            e.draw("standard_4")
            e.presentation_complete(e.state.round_id)
            out.append(teams(e))
        return out

    assert run(42) == run(42)
