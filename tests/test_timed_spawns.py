"""Timed spawns: wild Pokémon appear on a timer instead of when people chat."""
from __future__ import annotations

import random

from conftest import arun

import encounters
import guild_config
import main
import users


def _wild(channel):
    return [m for m in channel.messages if m.embed and "ENCOUNTER" in m.embed.title]


def test_new_servers_use_timed_spawns(bot):
    assert guild_config.get(bot.guild.id)["spawn_rate"] == "timed_10"
    assert guild_config.timed_interval(bot.guild.id) == 600
    assert guild_config.spawn_probability(bot.guild.id) == 0.0
    guild_config.update(bot.guild.id, spawn_rate="normal")
    assert guild_config.timed_interval(bot.guild.id) is None


def test_timed_spawn_waits_for_its_time_and_skips_busy_channels(bot):
    async def go():
        guild_config.update(bot.guild.id, spawn_rate="timed_5", spawn_channels=[bot.guild.general.id])
        random.seed(3)
        assert await encounters.timed_spawn(bot.guild, now=1000) is None  # first look only sets the timer
        due = encounters._next_timed[bot.guild.id]
        assert 1000 + 150 <= due <= 1000 + 450  # 5 minutes, give or take half
        assert await encounters.timed_spawn(bot.guild, now=due - 1) is None
        assert await encounters.timed_spawn(bot.guild, now=due) is not None
        assert len(_wild(bot.guild.general)) == 1

        # The Pokémon is still there at the next spawn time, so the channel is skipped.
        nxt = encounters._next_timed[bot.guild.id]
        assert await encounters.timed_spawn(bot.guild, now=nxt) is None
        assert len(_wild(bot.guild.general)) == 1

        # Once it's gone, the next one comes.
        for view in list(encounters.LIVE.values()):
            view.finish()
        nxt = encounters._next_timed[bot.guild.id]
        assert await encounters.timed_spawn(bot.guild, now=nxt) is not None
        assert len(_wild(bot.guild.general)) == 2
    arun(go())


def test_timed_spawn_without_spawn_channels_uses_last_chat_channel(bot, gary):
    async def go():
        guild_config.update(bot.guild.id, spawn_rate="timed_5", spawn_channels=[])
        await encounters.timed_spawn(bot.guild, now=0)
        due = encounters._next_timed[bot.guild.id]
        assert await encounters.timed_spawn(bot.guild, now=due) is None  # nobody has chatted yet

        class Message:
            pass

        m = Message()
        m.author, m.guild, m.channel = gary, bot.guild, bot.guild.general
        await main.on_message(m)
        due = encounters._next_timed[bot.guild.id]
        assert await encounters.timed_spawn(bot.guild, now=due) is not None
        assert len(_wild(bot.guild.general)) == 1
    arun(go())


def test_chatting_does_not_spawn_on_timed_servers(bot, gary):
    async def go():
        users.register(gary)

        class Message:
            pass

        for _ in range(200):
            m = Message()
            m.author, m.guild, m.channel = gary, bot.guild, bot.guild.general
            await main.on_message(m)
        assert not _wild(bot.guild.general)
    arun(go())


def test_turning_timed_spawns_off_clears_the_timer(bot):
    async def go():
        await encounters.timed_spawn(bot.guild, now=0)
        assert bot.guild.id in encounters._next_timed
        guild_config.update(bot.guild.id, spawn_rate="off")
        assert await encounters.timed_spawn(bot.guild, now=10 ** 9) is None
        assert bot.guild.id not in encounters._next_timed
    arun(go())


def test_wild_guide_says_how_this_server_spawns(bot, ash):
    import discord
    from fakes import button, selects

    async def go():
        dash = (await bot.run(ash, "setup")).sent[0]
        await bot.click(button(dash.view, "Quick Setup"), ash, dash)
        await bot.click(button(dash.view, "Create"), ash, dash)
        wild = bot.guild.get_channel(guild_config.get(bot.guild.id)["spawn_channels"][0])
        guide = wild.messages[0]
        assert "about every **10 minutes**" in guide.embed.description

        # Changing the spawn rate in /setup rewrites the guide that's already there (no new message).
        await bot.click(button(dash.view, "Spawns"), ash, dash)
        rate = [s for s in selects(dash.view) if not isinstance(s, discord.ui.RoleSelect)][0]
        await bot.select(rate, ["normal"], ash, dash)
        assert "**2%** chance" in guide.embed.description
        rate = [s for s in selects(dash.view) if not isinstance(s, discord.ui.RoleSelect)][0]
        await bot.select(rate, ["timed_60"], ash, dash)
        assert "about every **hour**" in guide.embed.description
        assert len([m for m in wild.messages if m.embed]) == 1
    arun(go())
