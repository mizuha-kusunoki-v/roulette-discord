from test_bot_control import call
from test_bot_handlers import GUILD, OWNER, env, interaction, member  # noqa: F401  (env は fixture)

from roulette_bot.checks import is_operator_only
from roulette_bot.operator_flow import OperatorRequestButton, OperatorTransferButton


def as_user(loop, bot, command, user_id, *args, name="user"):
    it = interaction(bot, user_id, name)
    loop.run_until_complete(command.callback(command.binding, it, *args))
    return it


def items(view):
    return list(view.children)


def restore(cls, custom_id, loop):
    """再起動後と同じく、custom_id だけからボタンを作り直す。"""
    match = cls.__discord_ui_compiled_template__.fullmatch(custom_id)
    assert match, custom_id
    return loop.run_until_complete(cls.from_custom_id(None, None, match))


def press(loop, bot, button, user_id, name="user"):
    it = interaction(bot, user_id, name)
    if loop.run_until_complete(button.interaction_check(it)):
        loop.run_until_complete(button.callback(it))
    return it


def session_of(loop, bot):
    return loop.run_until_complete(bot.sessions.get(GUILD))


def test_operator_list_is_open_to_everyone(env):
    loop, bot, cog = env
    assert not is_operator_only(cog.list_operators)
    assert not is_operator_only(cog.request_operator)
    assert is_operator_only(cog.transfer_operator)
    it = as_user(loop, bot, cog.list_operators, 555)
    fields = {f.name: f.value for f in it.log[0][2]["embed"].fields}
    assert fields["オーナー"] == f"<@{OWNER}>"


def test_request_and_approve_after_restart(env):
    loop, bot, cog = env
    it = as_user(loop, bot, cog.request_operator, 60, name="sixty")
    kind, content, kw = it.log[0]
    assert kind == "send" and kw.get("ephemeral") is None  # チャンネルに出す
    assert content == bot.messages.op_request_posted.format(user="<@60>")
    assert kw["allowed_mentions"].users is False and kw["allowed_mentions"].everyone is False
    approve_id, deny_id = [i.custom_id for i in items(kw["view"])]
    assert approve_id == "roulette:opreq:approve:60" and deny_id == "roulette:opreq:deny:60"

    approve = restore(OperatorRequestButton, approve_id, loop)

    # 操作者でない人は押せない
    it = press(loop, bot, approve, 70)
    assert it.log[0][1] == bot.messages.not_operator
    assert not session_of(loop, bot).is_operator(60)

    it = press(loop, bot, approve, OWNER)
    assert it.log[0][0] == "edit" and it.log[0][2]["view"] is None
    assert it.log[0][1] == bot.messages.op_request_approved.format(user="<@60>", by=f"<@{OWNER}>")
    s = session_of(loop, bot)
    assert s.is_operator(60) and s.display_name(60) == "sixty"

    # 操作者になった人は、もう申請できない
    it = as_user(loop, bot, cog.request_operator, 60)
    assert it.log[0][1] == bot.messages.op_request_already


def test_request_deny_and_owner(env):
    loop, bot, cog = env
    it = as_user(loop, bot, cog.request_operator, OWNER)
    assert it.log[0][1] == bot.messages.op_request_owner

    deny = restore(OperatorRequestButton, "roulette:opreq:deny:60", loop)
    it = press(loop, bot, deny, OWNER)
    assert it.log[0][1] == bot.messages.op_request_denied.format(user="<@60>", by=f"<@{OWNER}>")
    assert not session_of(loop, bot).is_operator(60)


def make_operator(loop, bot, cog, user_id):
    call(loop, bot, cog.add_operator, member(user_id, f"op{user_id}"))


def test_transfer_accept(env):
    loop, bot, cog = env
    make_operator(loop, bot, cog, 50)

    it = as_user(loop, bot, cog.transfer_operator, 50, member(60, "sixty"))
    _, content, kw = it.log[0]
    assert content == bot.messages.op_transfer_offer.format(to="<@60>", from_="<@50>")
    allowed = kw["allowed_mentions"]
    assert [u.id for u in allowed.users] == [60] and allowed.everyone is False and allowed.roles is False
    accept_id = items(kw["view"])[0].custom_id
    assert accept_id == "roulette:optransfer:accept:50:60"

    accept = restore(OperatorTransferButton, accept_id, loop)
    it = press(loop, bot, accept, 70)  # 指名されていない人
    assert it.log[0][1] == bot.messages.op_transfer_not_target

    it = press(loop, bot, accept, 60, name="sixty")
    assert it.log[0][1] == bot.messages.op_transfer_done.format(to="<@60>", from_="<@50>")
    s = session_of(loop, bot)
    assert s.is_operator(60) and not s.is_operator(50) and s.display_name(60) == "sixty"


def test_transfer_decline_and_stale(env):
    loop, bot, cog = env
    make_operator(loop, bot, cog, 50)

    decline = restore(OperatorTransferButton, "roulette:optransfer:decline:50:60", loop)
    it = press(loop, bot, decline, 60)
    assert it.log[0][1] == bot.messages.op_transfer_declined.format(to="<@60>")
    assert session_of(loop, bot).is_operator(50)

    # 申し出の後に、譲渡した人が外されていたら無効
    call(loop, bot, cog.remove_operator, "50")
    accept = restore(OperatorTransferButton, "roulette:optransfer:accept:50:60", loop)
    it = press(loop, bot, accept, 60)
    assert it.log[0][1] == bot.messages.op_transfer_stale.format(from_="<@50>")
    assert not session_of(loop, bot).is_operator(60)


def test_transfer_rejections(env):
    loop, bot, cog = env
    make_operator(loop, bot, cog, 50)
    make_operator(loop, bot, cog, 51)
    m = bot.messages

    it = as_user(loop, bot, cog.transfer_operator, OWNER, member(60, "x"))
    assert it.log[0][1] == m.op_transfer_owner
    it = as_user(loop, bot, cog.transfer_operator, 50, member(50, "self"))
    assert it.log[0][1] == m.op_transfer_self
    it = as_user(loop, bot, cog.transfer_operator, 50, member(61, "bot", is_bot=True))
    assert it.log[0][1] == m.bots_cannot_join
    it = as_user(loop, bot, cog.transfer_operator, 50, member(OWNER, "owner"))
    assert it.log[0][1] == m.operator_is_owner.format(user=f"<@{OWNER}>")
    it = as_user(loop, bot, cog.transfer_operator, 50, member(51, "op51"))
    assert it.log[0][1] == m.operator_already.format(user="<@51>")
