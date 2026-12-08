import asyncio
import random
import re

import pytest

from roulette_bot.config import ConfigError, Settings
from roulette_bot.messages import Messages, get_messages
from roulette_bot.session import JoinResult, SessionManager
from roulette_bot.store import GuildData, Store
from roulette_core import RestrictionItem, RouletteError


def run(coro):
    return asyncio.run(coro)


# ── 設定 ─────────────────────────────────────────────────────────────────────


def test_settings_from_env():
    s = Settings.from_env({
        "DISCORD_TOKEN": "SECRET-TOKEN", "GUILD_IDS": "1, 2", "OWNER_IDS": "3",
        "PARTICIPANT_LIMIT": "50", "MENTION_SELECTED": "false",
    })
    assert s.guild_ids == (1, 2) and s.owner_ids == frozenset({3})
    assert s.participant_limit == 50 and s.mention_selected is False
    assert "SECRET-TOKEN" not in repr(s)  # トークンはログなどに出さない


@pytest.mark.parametrize("env", [
    {"GUILD_IDS": "1"},
    {"DISCORD_TOKEN": "t"},
    {"DISCORD_TOKEN": "t", "GUILD_IDS": "abc"},
    {"DISCORD_TOKEN": "t", "GUILD_IDS": "1", "PARTICIPANT_LIMIT": "3"},
    {"DISCORD_TOKEN": "t", "GUILD_IDS": "1", "MENTION_SELECTED": "maybe"},
])
def test_settings_errors(env):
    with pytest.raises(ConfigError):
        Settings.from_env(env)


def test_unknown_tone():
    with pytest.raises(ValueError):
        get_messages("nope")


def test_all_core_english_errors_are_translated():
    """コアが出す英語のエラー文に、利用者向けの訳があること。"""
    from pathlib import Path

    src = "".join(p.read_text(encoding="utf-8") for p in Path("src/roulette_core").glob("*.py"))
    english = set(re.findall(r'(?:RouletteError|NotFoundError)\(\s*f?"([a-z][^"{]*)"', src))
    assert english, "抽出できていない"
    english.add("weight must be between 1 and 5")
    english.discard("weight must be between ")
    assert english <= set(Messages.core_errors)


# ── 保存 ─────────────────────────────────────────────────────────────────────


def test_store_round_trip(tmp_path):
    async def main():
        store = Store(tmp_path / "sub" / "x.db")
        await store.open()
        assert await store.load(1) is None
        data = GuildData(operators=["5"], names={"5": "five"})
        data.roulette.participants = ["5"]
        await store.save(1, data)
        await store.save(1, data)  # 上書き
        loaded = await store.load(1)
        await store.close()
        return loaded

    assert run(main()) == GuildData(
        operators=["5"], names={"5": "five"},
        roulette=GuildData().roulette.model_copy(update={"participants": ["5"]}),
    )


# ── セッション ───────────────────────────────────────────────────────────────


def make_manager(tmp_path, limit=5):
    store = Store(tmp_path / "x.db")
    return store, SessionManager(store, participant_limit=limit, rng_factory=lambda: random.Random(0))


def test_join_leave_full_and_persist(tmp_path):
    async def main():
        store, mgr = make_manager(tmp_path, limit=4)
        await store.open()
        s = await mgr.get(10)
        assert await mgr.get(10) is s
        async with s.transaction():
            results = [s.join(i, f"user{i}") for i in (1, 2, 1, 3, 4, 5)]
            assert s.leave(2) is True and s.leave(2) is False
        assert results == [JoinResult.JOINED, JoinResult.JOINED, JoinResult.ALREADY,
                           JoinResult.JOINED, JoinResult.JOINED, JoinResult.FULL]

        # 別のマネージャーで読み直しても同じ
        mgr2 = SessionManager(store, participant_limit=4)
        s2 = await mgr2.get(10)
        assert s2.participants == ["1", "3", "4"]
        assert s2.display_name(5) == "user5" and s2.display_name(99) == "ID:99"
        assert (await mgr2.get(11)).participants == []
        await store.close()

    run(main())


def test_transaction_rolls_back_on_error(tmp_path):
    async def main():
        store, mgr = make_manager(tmp_path)
        await store.open()
        s = await mgr.get(1)
        async with s.transaction():
            s.join(1, "a")
        with pytest.raises(RouletteError):
            async with s.transaction():
                s.join(2, "b")
                s.add_operator(9, "op")
                s.roulette.draw("standard_4")  # 参加者が足りない
        assert s.participants == ["1"] and s.operators == []
        assert (await store.load(1)).roulette.participants == ["1"]
        await store.close()

    run(main())


def test_operators(tmp_path):
    async def main():
        store, mgr = make_manager(tmp_path)
        await store.open()
        s = await mgr.get(1)
        async with s.transaction():
            assert s.add_operator(7, "seven") is True
            assert s.add_operator(7, "seven") is False
        assert s.is_operator(7) and s.is_operator("7") and not s.is_operator(8)
        async with s.transaction():
            assert s.remove_operator(7) is True
            assert s.remove_operator(7) is False
        await store.close()

    run(main())


def test_new_session_resets_data_and_keeps_settings(tmp_path):
    async def main():
        store, mgr = make_manager(tmp_path, limit=10)
        await store.open()
        s = await mgr.get(1)
        async with s.transaction():
            s.add_operator(100, "op")
            for i in range(6):
                s.join(i, f"u{i}")
            s.roulette.set_draw_settings(4, True)
            s.roulette.draw("standard_4")
            s.restriction.set_items([RestrictionItem(id="r1", name="縛り")])
            s.restriction.set_exclude_recent(2)
            s.restriction.spin_and_record()
        async with s.transaction():
            s.new_session()
        return s, await store.load(1)

    s, saved = run(main())
    for data in (s.snapshot(), saved):
        assert data.roulette.participants == [] and data.roulette.history == []
        assert data.roulette.miss_threshold == 4 and data.roulette.enable_auto_force is True
        assert data.operators == ["100"] and data.names == {"100": "op"}
        assert [i.name for i in data.restriction.items] == ["縛り"]
        assert data.restriction.items[0].use_count == 0
        assert data.restriction.history == [] and data.restriction.exclude_recent_count == 2
        assert data.session_started_at is not None


# ── コマンド定義 ─────────────────────────────────────────────────────────────


def test_command_tree_is_valid(tmp_path):
    from roulette_bot.bot import RouletteBot
    from roulette_bot.views import JoinPanelView

    async def main():
        bot = RouletteBot(Settings(token="x", guild_ids=(123,), data_dir=tmp_path))
        from roulette_bot.cogs.roulette import RouletteCog

        from roulette_bot.cogs.restriction import RestrictionCog

        await bot.add_cog(RouletteCog(bot), guilds=bot.guild_objects)
        await bot.add_cog(RestrictionCog(bot), guilds=bot.guild_objects)
        JoinPanelView(bot)
        cmds = bot.tree.get_commands(guild=bot.guild_objects[0])
        payload = [c.to_dict(bot.tree) for c in cmds]
        assert bot.tree.get_commands() == []  # グローバルには登録しない
        await bot.close()
        return payload

    payload = run(main())
    assert [c["name"] for c in payload] == ["roulette", "縛り"]
    assert {o["name"] for o in payload[1]["options"]} == {"抽選", "追加", "削除", "一覧", "除外回数"}
    for sub in payload[1]["options"]:
        assert 1 <= len(sub["description"]) <= 100
    subs = {o["name"] for o in payload[0]["options"]}
    assert subs == {"参加", "退出", "参加パネル", "参加者追加", "参加者削除", "参加者一覧",
                    "操作者追加", "操作者削除", "操作者一覧", "新規開催", "抽選",
                    "強制", "強制解除", "除外", "除外解除", "設定", "状態", "履歴", "履歴削除",
                    "コマンド一覧", "操作者申請", "操作者譲渡", "マニュアル"}
    for sub in payload[0]["options"]:
        assert 1 <= len(sub["description"]) <= 100
