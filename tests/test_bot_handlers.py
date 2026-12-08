"""Discord に接続せず、偽のインタラクションでコマンドとボタンの処理を動かす。"""

import asyncio
from types import SimpleNamespace

import pytest

from roulette_bot.bot import RouletteBot
from roulette_bot.checks import GuildNotAllowed, NotOperator, can_operate, ensure_operator
from roulette_bot.cogs.roulette import RouletteCog
from roulette_bot.config import Settings
from roulette_bot.views import JoinPanelView

GUILD = 123
OWNER = 1


class FakeResponse:
    def __init__(self, log):
        self.log = log
        self._done = False

    def is_done(self):
        return self._done

    async def send_message(self, content=None, **kw):
        self._done = True
        self.log.append(("send", content, kw))

    async def edit_message(self, **kw):
        self._done = True
        self.log.append(("edit", kw.get("content"), kw))


class FakeFollowup:
    def __init__(self, log):
        self.log = log

    async def send(self, content=None, **kw):
        self.log.append(("followup", content, kw))


def interaction(bot, user_id, name="user", guild_id=GUILD, is_bot=False):
    log = []

    async def edit_original_response(**kw):
        log.append(("edit_original", kw.get("content"), kw))

    it = SimpleNamespace(
        edit_original_response=edit_original_response,
        client=bot,
        guild_id=guild_id,
        user=SimpleNamespace(id=user_id, display_name=name, bot=is_bot),
        response=FakeResponse(log),
        followup=FakeFollowup(log),
        log=log,
    )
    return it


def member(user_id, name, is_bot=False):
    return SimpleNamespace(id=user_id, display_name=name, bot=is_bot)


@pytest.fixture
def env(tmp_path):
    async def make():
        bot = RouletteBot(Settings(token="x", guild_ids=(GUILD,), owner_ids=frozenset({OWNER}), data_dir=tmp_path))
        await bot.store.open()
        cog = RouletteCog(bot, reveal_interval=0)
        return bot, cog

    loop = asyncio.new_event_loop()
    bot, cog = loop.run_until_complete(make())
    yield loop, bot, cog
    loop.run_until_complete(bot.store.close())
    loop.close()


def test_permissions(env):
    loop, bot, cog = env
    run = loop.run_until_complete
    assert run(can_operate(interaction(bot, OWNER))) is True
    with pytest.raises(NotOperator):
        run(ensure_operator(interaction(bot, 50)))
    with pytest.raises(GuildNotAllowed):
        run(ensure_operator(interaction(bot, 50, guild_id=999)))
    with pytest.raises(GuildNotAllowed):
        run(ensure_operator(interaction(bot, 50, guild_id=None)))

    # オーナーが操作者を登録すると、その人も操作できる
    run(cog.add_operator.callback(cog, interaction(bot, OWNER), member(50, "op")))
    assert run(can_operate(interaction(bot, 50))) is True
    # オーナーは登録しない
    it = interaction(bot, 50)
    run(cog.add_operator.callback(cog, it, member(OWNER, "owner")))
    assert "オーナー" in it.log[0][1]
    run(cog.remove_operator.callback(cog, interaction(bot, 50), "50"))
    with pytest.raises(NotOperator):
        run(ensure_operator(interaction(bot, 50)))


def test_join_commands_and_panel(env):
    loop, bot, cog = env
    run = loop.run_until_complete

    it = interaction(bot, 10, "ten")
    run(cog.join.callback(cog, it))
    assert it.log[0][1] == bot.messages.joined and it.log[0][2]["ephemeral"] is True

    view = JoinPanelView(bot)
    it = interaction(bot, 11, "eleven")
    run(view.join_button.callback(it))
    kind, _, kw = it.log[0]
    assert kind == "edit" and kw["embed"].fields[0].value == "2 / 200 人"
    assert it.log[1][0] == "followup" and it.log[1][1] == bot.messages.joined

    it = interaction(bot, 11)
    run(view.leave_button.callback(it))
    assert it.log[0][2]["embed"].fields[0].value == "1 / 200 人"
    assert it.log[1][1] == bot.messages.left

    session = run(bot.sessions.get(GUILD))
    assert session.participants == ["10"]


def test_operator_participant_management(env):
    loop, bot, cog = env
    run = loop.run_until_complete
    op = lambda: interaction(bot, OWNER)  # noqa: E731

    it = op()
    run(cog.add_participant.callback(cog, it, member(20, "twenty")))
    assert "<@20>" in it.log[0][1]
    it = op()
    run(cog.add_participant.callback(cog, it, member(21, "botty", is_bot=True)))
    assert it.log[0][1] == bot.messages.bots_cannot_join

    choices = run(cog.participant_autocomplete(op(), "twen"))
    assert [(c.name, c.value) for c in choices] == [("twenty", "20")]

    it = op()
    run(cog.list_participants.callback(cog, it))
    assert "<@20> (twenty)" in it.log[0][2]["embeds"][0].description

    it = op()
    run(cog.remove_participant.callback(cog, it, "20"))
    assert "<@20>" in it.log[0][1]
    it = op()
    run(cog.remove_participant.callback(cog, it, "20"))
    assert it.log[0][1] == bot.messages.participant_not_found


def test_new_session_confirm_flow(env):
    loop, bot, cog = env
    run = loop.run_until_complete
    run(cog.join.callback(cog, interaction(bot, 10)))

    it = interaction(bot, OWNER)
    run(cog.new_session.callback(cog, it))
    view = it.log[0][2]["view"]

    # 他人は押せない
    other = interaction(bot, 99)
    assert run(view.interaction_check(other)) is False

    btn = interaction(bot, OWNER)
    run(view.confirm_button.callback(btn))
    assert btn.log[0][1] == bot.messages.new_session_done
    assert btn.log[1][0] == "followup" and btn.log[1][1] == bot.messages.new_session_announce
    assert run(bot.sessions.get(GUILD)).participants == []


def test_error_reporting(env):
    loop, bot, cog = env
    run = loop.run_until_complete
    from roulette_core import RouletteError

    it = interaction(bot, 50)
    run(bot.report_error(it, NotOperator()))
    assert it.log[0][1] == bot.messages.not_operator
    it = interaction(bot, 50)
    run(bot.report_error(it, RouletteError("not enough eligible participants")))
    assert "参加者が足りません" in it.log[0][1]
