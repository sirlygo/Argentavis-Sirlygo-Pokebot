"""The /setup dashboard: every page, button and dropdown."""
import discord

import db
import guild_config
import spawns
import users
from conftest import arun
from fakes import button, selects


def test_dashboard_pages_and_settings(bot, ash, gary):
    async def go():
        dash = (await bot.run(ash, "setup")).sent[0]
        assert dash.ephemeral

        i = await bot.click(button(dash.view, "Quick Setup"), gary, dash)
        assert "Manage Server" in i.text()
        await bot.click(button(dash.view, "Quick Setup"), ash, dash)
        assert "preview" in dash.embed.title and len(bot.guild._channels) == 1  # nothing made yet
        await bot.click(button(dash.view, "Create"), ash, dash)
        names = sorted(c.name for c in bot.guild._channels.values())
        assert {"🌿〢ᴡɪʟᴅ-ᴘᴏᴋᴇᴍᴏɴ", "⚔️〢ʙᴀᴛᴛʟᴇ-ᴀʀᴇɴᴀ", "🏥〢ᴘᴏᴋᴇᴍᴏɴ-ᴄᴇɴᴛᴇʀ"} <= set(names)
        await bot.click(button(dash.view, "Quick Setup"), ash, dash)
        await bot.click(button(dash.view, "Create"), ash, dash)  # running it again reuses channels
        assert sorted(c.name for c in bot.guild._channels.values()) == names

        wild = next(c for c in bot.guild.text_channels if "ᴡɪʟᴅ" in c.name)
        chan_selects = selects(dash.view, discord.ui.ChannelSelect)
        await bot.select(chan_selects[0], [wild, bot.guild.general], ash, dash)
        assert guild_config.get(bot.guild.id)["spawn_channels"] == [wild.id, bot.guild.general.id]
        await bot.click(button(dash.view, "Test Spawn"), ash, dash)
        assert "appeared" in dash.embed.description

        # Spawns page
        await bot.click(button(dash.view, "Spawns"), ash, dash)
        rate, cooldown, tz = [s for s in selects(dash.view) if not isinstance(s, discord.ui.RoleSelect)]
        await bot.select(rate, ["frequent"], ash, dash)
        assert guild_config.get(bot.guild.id)["spawn_rate"] == "frequent"
        rate, cooldown, tz = [s for s in selects(dash.view) if not isinstance(s, discord.ui.RoleSelect)]
        await bot.select(cooldown, ["120"], ash, dash)
        assert guild_config.get(bot.guild.id)["spawn_cooldown"] == 120
        role = bot.guild.add_role("Pokémon Hunters")
        await bot.select(selects(dash.view, discord.ui.RoleSelect)[0], [role], ash, dash)
        assert guild_config.get(bot.guild.id)["ping_role"] == role.id
        rate, cooldown, tz = [s for s in selects(dash.view) if not isinstance(s, discord.ui.RoleSelect)]
        await bot.select(tz, ["Asia/Tokyo"], ash, dash)
        assert guild_config.get(bot.guild.id)["timezone"] == "Asia/Tokyo"
        rate, cooldown, tz = [s for s in selects(dash.view) if not isinstance(s, discord.ui.RoleSelect)]
        await bot.select(tz, ["off"], ash, dash)
        assert guild_config.get(bot.guild.id)["time_of_day"] is False

        # Biomes page
        await bot.click(button(dash.view, "Biomes"), ash, dash)
        channel_pick, biome = selects(dash.view)
        await bot.select(channel_pick, [str(wild.id)], ash, dash)
        channel_pick, biome = selects(dash.view)
        await bot.select(biome, ["water"], ash, dash)
        assert guild_config.channel_biome(bot.guild.id, wild.id) == "water"
        assert "Lake" in dash.embed.fields[0].value

        # Rewards & profiles
        await bot.click(button(dash.view, "Rewards"), ash, dash)
        i = await bot.click(button(dash.view, "Set BP"), ash, dash)
        await bot.submit_modal(i.response.modal, ash, dash, amount="abc")
        assert guild_config.get(bot.guild.id)["bp_per_message"] == 1
        await bot.submit_modal(i.response.modal, ash, dash, amount="5")
        assert guild_config.get(bot.guild.id)["bp_per_message"] == 5
        assert "Rewards:" in dash.embed.description  # stays on the same page
        await bot.select(selects(dash.view)[0], ["separate"], ash, dash)
        assert guild_config.get(bot.guild.id)["separate_profiles"] is True

        # Remove only the channels Mew made
        await bot.click(button(dash.view, "Channels"), ash, dash)
        i = await bot.click(button(dash.view, "Remove"), ash, dash)
        confirm = i.sent[0]
        await bot.click(button(confirm.view, "Delete"), ash, confirm)
        assert [c.name for c in bot.guild._channels.values()] == ["general"]
        assert guild_config.get(bot.guild.id)["spawn_channels"] == [bot.guild.general.id]
    arun(go())


def test_ping_role_mentions_on_rare_spawns(bot, ash):
    async def go():
        import encounters
        role = bot.guild.add_role("Hunters")
        guild_config.update(bot.guild.id, ping_role=role.id)
        common = spawns.roll(tier="common")
        common.mon.shiny = False
        msg = await encounters.new_encounter(bot.guild.general, spawn=common)
        assert not msg.content
        legend = spawns.roll(tier="legendary")
        msg = await encounters.new_encounter(bot.guild.general, spawn=legend)
        assert f"<@&{role.id}>" in msg.content
    arun(go())


def test_separate_profiles_are_isolated(bot, ash):
    async def go():
        await bot.run(ash, "profile")
        db.USERS[ash.id]["bp"] = 777
        db.USERS.save_item(ash.id)
        guild_config.update(bot.guild.id, separate_profiles=True)
        await bot.run(ash, "profile")
        assert db.current_scope() == str(bot.guild.id)
        assert db.USERS[ash.id]["bp"] == 0  # fresh profile here
        guild_config.update(bot.guild.id, separate_profiles=False)
        await bot.run(ash, "profile")
        assert db.USERS[ash.id]["bp"] == 777  # shared profile untouched
    arun(go())
