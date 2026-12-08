from test_bot_control import call
from test_bot_handlers import GUILD, OWNER, env, interaction  # noqa: F401  (env は fixture)

from roulette_bot.cogs.restriction import RestrictionCog


def help_text(loop, bot, cog, user_id):
    it = interaction(bot, user_id)
    loop.run_until_complete(cog.show_help.callback(cog, it))
    assert it.log[0][2]["ephemeral"] is True
    return "\n".join(e.description for e in it.log[0][2]["embeds"])


def register(loop, bot, cog):
    loop.run_until_complete(bot.add_cog(cog, guilds=bot.guild_objects))
    loop.run_until_complete(bot.add_cog(RestrictionCog(bot), guilds=bot.guild_objects))


def test_help_for_operator_lists_all_commands(env):
    loop, bot, cog = env
    register(loop, bot, cog)
    text = help_text(loop, bot, cog, OWNER)

    assert "`/roulette 参加` — 抽選に参加します" in text
    assert "`/roulette コマンド一覧` — 使えるコマンドの一覧を表示します" in text
    # 操作者向けは見出しの後に、(操作者) を外して並ぶ
    operator_part = text.split(bot.messages.help_operator)[1]
    assert "`/roulette 抽選` — 参加者から 2対2 のチームを抽選します" in operator_part
    assert "`/縛り 追加` — 縛りを追加します" in operator_part
    assert "(操作者)" not in text
    # 全コマンドが1回ずつ出る
    assert text.count("`/roulette ") == 23 and text.count("`/縛り ") == 5


def test_help_for_member_hides_operator_commands(env):
    loop, bot, cog = env
    register(loop, bot, cog)
    text = help_text(loop, bot, cog, 555)
    assert "`/roulette 参加`" in text and "`/roulette 退出`" in text
    assert "抽選します" not in text and "/縛り" not in text
    assert bot.messages.help_operator_hidden in text


def test_help_uses_clickable_links_after_sync(env):
    loop, bot, cog = env
    register(loop, bot, cog)
    bot.command_ids[GUILD] = {"roulette": 111, "縛り": 222}
    text = help_text(loop, bot, cog, OWNER)
    assert "</roulette 参加:111> — 抽選に参加します" in text
    assert "</縛り 抽選:222>" in text
