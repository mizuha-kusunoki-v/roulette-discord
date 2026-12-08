import random
from collections import Counter

import pytest
from helpers import ScriptedRng

from roulette_core import RestrictionEngine, RestrictionItem, RouletteError


def item(id_, weight=1, enabled=True, use_count=0):
    return RestrictionItem(id=id_, name=f"name-{id_}", weight=weight, enabled=enabled, use_count=use_count)


def test_weights_passed_for_enabled_items_only():
    rng = ScriptedRng()
    e = RestrictionEngine(rng=rng)
    e.set_items([item("a", 3), item("b", 0), item("c", 5, enabled=False)])
    e.spin()
    population, weights = rng.choices_calls[0]
    assert [i.id for i in population] == ["a", "b"]
    assert weights == [3, 1]  # 重み 0 以下は 1 として扱う


def test_weighted_distribution_follows_weights():
    e = RestrictionEngine(rng=random.Random(0))
    e.set_items([item("a", 1), item("b", 4)])
    counts = Counter(e.spin_and_record().id for _ in range(5000))
    assert 0.75 < counts["b"] / 5000 < 0.85


def test_recent_items_are_excluded():
    rng = ScriptedRng()
    e = RestrictionEngine(rng=rng)
    e.set_items([item("a"), item("b"), item("c")])
    e.state.history = ["a", "b", "c", "a"]
    e.set_exclude_recent(2)
    e.spin()
    population, _ = rng.choices_calls[0]
    assert [i.id for i in population] == ["b"]


def test_fallback_when_all_items_excluded():
    rng = ScriptedRng()
    e = RestrictionEngine(rng=rng)
    e.set_items([item("a"), item("b"), item("c", enabled=False)])
    e.state.history = ["a", "b"]
    e.set_exclude_recent(5)
    e.spin()
    population, _ = rng.choices_calls[0]
    assert [i.id for i in population] == ["a", "b"]


def test_no_enabled_items_error():
    e = RestrictionEngine(rng=random.Random(0))
    e.set_items([item("a", enabled=False)])
    with pytest.raises(RouletteError, match="no eligible items"):
        e.spin()


def test_spin_records_only_on_presentation_complete():
    e = RestrictionEngine(rng=random.Random(0))
    e.set_items([item("a")])
    round_id = e.spin("チームA")
    assert e.state.history == [] and e.state.items[0].use_count == 0
    with pytest.raises(RouletteError, match="already spinning"):
        e.spin()
    assert e.presentation_complete("other") is False
    assert e.presentation_complete(round_id) is True
    assert e.state.history == ["a"] and e.state.items[0].use_count == 1
    assert e.state.target == "チームA" and e.state.phase == "result"


def test_spin_and_record():
    e = RestrictionEngine(rng=random.Random(0))
    e.set_items([item("a")])
    assert e.spin_and_record().use_count == 1
    picked = e.spin_and_record()
    assert picked.id == "a" and picked.use_count == 2
    assert e.state.history == ["a", "a"] and e.state.items[0].use_count == 2


def test_set_items_keeps_use_count():
    e = RestrictionEngine()
    e.set_items([item("a", use_count=4)])
    e.set_items([item("a"), item("b", use_count=2)])
    assert [i.use_count for i in e.state.items] == [4, 2]


def test_reset_keeps_items_history_and_exclude_count():
    e = RestrictionEngine(rng=random.Random(0))
    e.set_items([item("a")])
    e.set_exclude_recent(3)
    e.spin_and_record("x")
    e.reset()
    s = e.state
    assert [i.id for i in s.items] == ["a"] and s.history == ["a"]
    assert s.exclude_recent_count == 3
    assert s.result is None and s.phase == "idle" and s.target == ""


def test_exclude_recent_clamped_at_zero():
    e = RestrictionEngine()
    e.set_exclude_recent(-2)
    assert e.state.exclude_recent_count == 0


def test_add_and_remove_item():
    e = RestrictionEngine(id_factory=lambda: "fixed")
    added = e.add_item("  縛りA ", weight=2)
    assert (added.id, added.name, added.weight) == ("fixed", "縛りA", 2)
    with pytest.raises(RouletteError):
        e.add_item("x", weight=6)
    with pytest.raises(RouletteError):
        e.add_item("   ")
    assert e.remove_item("fixed").name == "縛りA"
    assert e.remove_item("fixed") is None
