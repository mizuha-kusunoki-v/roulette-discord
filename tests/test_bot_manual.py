from test_bot_handlers import GUILD, OWNER, env, interaction  # noqa: F401  (env は fixture)
from test_bot_help import register

from roulette_bot.cogs.roulette import RouletteCog
from roulette_bot.messages import Messages


def manual(loop, bot, cog, user_id):
    it = interaction(bot, user_id)
    loop.run_until_complete(cog.show_manual.callback(cog, it))
    assert it.log[0][2]["ephemeral"] is True
    return it.log[0][2]["embed"]


def test_manual_for_member_shows_participant_part_only(env):
    loop, bot, cog = env
    embed = manual(loop, bot, cog, 555)
    m = bot.messages
    assert embed.title == m.manual_title
    assert f"## {m.manual_everyone_title}" in embed.description
    assert m.manual_operator_title not in embed.description
    assert "`/roulette 参加`" in embed.description
    assert "`/roulette コマンド一覧`" in embed.description  # 末尾の案内


def test_manual_for_operator_shows_both_parts_with_links(env):
    loop, bot, cog = env
    # 実際の ID と同じ桁数にして、文字数の上限に収まるか確かめる
    bot.command_ids[GUILD] = {"roulette": 10**18, "縛り": 2 * 10**18}
    embed = manual(loop, bot, cog, OWNER)
    text = embed.description
    assert f"## {bot.messages.manual_operator_title}" in text
    assert f"</roulette 新規開催:{10**18}>" in text and f"</縛り 抽選:{2 * 10**18}>" in text
    assert "{/" not in text and "`/" not in text
    assert len(text) <= 4096


def test_manual_mentions_only_existing_commands(env):
    loop, bot, cog = env
    register(loop, bot, cog)
    existing = {
        (group.name, sub.name)
        for group in bot.tree.get_commands(guild=bot.guild_objects[0])
        for sub in group.commands
    }
    referenced = set()
    for name in ("manual_everyone", "manual_operator", "manual_footer"):
        referenced |= {(g, c) for g, c in RouletteCog.COMMAND_TOKEN.findall(getattr(Messages, name))}
    assert referenced, "マニュアルからコマンドを読み取れていない"
    assert referenced <= existing, f"存在しないコマンド: {referenced - existing}"
