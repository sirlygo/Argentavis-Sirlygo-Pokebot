"""The auction house, and the gym / leaderboard / auction channels."""
import time

import discord

import auction
import battle
import board
import classes
import db
import guild_config
import persist
from conftest import arun
from fakes import FakeClient, FakeMember, button, selects
import users


def give(uid, name, level=30):
    users.catch_pokemon(uid, classes.Individual(classes.Species.load_index(name), level=level), "pokeball")


def species_of(uid):
    return [classes.Individual.from_dict(p).species.name for p in db.USERS[uid]["pokemon"]]


def choice(value):
    return type("C", (), {"value": value})()


async def bid(bot, msg, user, amount):
    i = await bot.click(button(msg.view, "Bid"), user, msg)
    if i.response.modal is None:
        return i
    return await bot.submit_modal(i.response.modal, user, msg, amount=str(amount))


def test_auction_bidding_outbid_refund_and_sale(bot, ash, gary):
    misty = FakeMember(333, "Misty")

    async def go():
        for u in (ash, gary, misty):
            await bot.run(u, "profile")
            db.USERS[u.id]["bp"] = 1000
            db.USERS.save_item(u.id)
        give(ash.id, "pikachu")
        give(ash.id, "eevee")
        i = await bot.run(ash, "auction sell", starting_bid=100, pokemon=2)
        assert "is up" in i.text()
        assert species_of(ash.id) == ["Pikachu"]  # held by the auction house
        msg = bot.guild.general.messages[-1]
        assert "Eevee" in msg.embed.title

        assert "own auction" in (await bid(bot, msg, ash, 200)).text()
        assert "at least 100" in (await bid(bot, msg, gary, 50)).text()
        await bid(bot, msg, gary, 150)
        assert db.USERS[gary.id]["bp"] == 850  # held while winning
        assert "at least 158" in (await bid(bot, msg, misty, 155)).text()
        await bid(bot, msg, misty, 300)
        assert db.USERS[gary.id]["bp"] == 1000 and db.USERS[misty.id]["bp"] == 700  # Gary refunded
        assert "Misty" in msg.embed.fields[1].value

        i = await bot.click(button(msg.view, "Cancel"), ash, msg)
        assert "already bid" in i.text()

        await persist.sweep(time.time() + 25 * 3600)
        assert "Sold" in msg.embed.title
        assert "Eevee" in species_of(misty.id)
        assert db.USERS[ash.id]["bp"] == 1000 + 300 - 15  # 5% fee
        assert any("won" in (m.content or "") for m in bot.guild.general.messages)
    arun(go())


def test_buy_now_cancel_unsold_items_and_restart(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
            db.USERS[u.id]["bp"] = 5000
        db.USERS[ash.id]["items"]["leftovers"] = 3
        db.USERS.save_item(ash.id)
        give(ash.id, "pikachu")

        i = await bot.run(ash, "auction sell", starting_bid=500, buy_now=400, item="leftovers")
        assert "higher than the starting bid" in i.text()
        i = await bot.run(ash, "auction sell", starting_bid=100, item="leftovers", quantity=5)
        assert "only have 3" in i.text()
        i = await bot.run(ash, "auction sell", starting_bid=1, pokemon=1)
        assert "last Pokémon" in i.text()

        await bot.run(ash, "auction sell", starting_bid=100, buy_now=900, item="leftovers", quantity=2)
        msg = bot.guild.general.messages[-1]
        assert db.USERS[ash.id]["items"]["leftovers"] == 1
        await bid(bot, msg, gary, 100)
        listing = msg.view
        # Restart: the listing and its bid survive
        persist._TRACKED.clear()
        db.USERS.clear_cache()
        client = FakeClient([bot.guild])
        await persist.restore_all(client)
        restored = client.views[msg.id]
        assert restored is not listing and restored.bid == 100 and restored.bidder.id == gary.id
        assert "Leftovers ×2" in (await bot.run(gary, "auction list")).text()
        await bot.click(button(restored, "Buy Now"), gary, msg)
        assert "Bought" in msg.embed.title
        assert db.USERS[gary.id]["items"]["leftovers"] == 2
        assert db.USERS[gary.id]["bp"] == 5000 - 900  # the earlier bid was refunded
        assert db.USERS[ash.id]["bp"] == 5000 + 900 - 45

        await bot.run(ash, "auction sell", starting_bid=10, item="leftovers")
        msg = bot.guild.general.messages[-1]
        await bot.click(button(msg.view, "Cancel"), ash, msg)
        assert db.USERS[ash.id]["items"]["leftovers"] == 1

        await bot.run(ash, "auction sell", starting_bid=10, item="leftovers", duration=choice(1))
        msg = bot.guild.general.messages[-1]
        await persist.sweep(time.time() + 2 * 3600)
        assert "Unsold" in msg.embed.title and db.USERS[ash.id]["items"]["leftovers"] == 1
        assert "Nothing is up" in (await bot.run(ash, "auction list")).text()
    arun(go())


def test_anti_snipe_extends_the_end(ash, gary):
    users.register(ash)
    users.register(gary)
    db.USERS[gary.id]["bp"] = 500
    listing = auction.Listing(ash, {"kind": "item", "key": "potion", "qty": 1}, 10, None, 1)
    near_end = listing.expires_at - 30
    ok, text = listing.place_bid(gary, 20, now=near_end)
    assert ok and "extended" in text and listing.expires_at == near_end + auction.ANTI_SNIPE


def test_quick_setup_makes_hub_channels_and_live_leaderboard(bot, ash):
    async def go():
        await bot.run(ash, "profile")
        dash = (await bot.run(ash, "setup")).sent[0]
        await bot.click(button(dash.view, "Quick Setup"), ash, dash)
        assert "auction-house" in "".join(dash.embed.description.split()).lower() or "ᴀᴜᴄᴛɪᴏɴ" in dash.embed.description
        await bot.click(button(dash.view, "Create"), ash, dash)
        config = guild_config.get(bot.guild.id)
        gym = bot.guild.get_channel(config["gym_channel"])
        lb = bot.guild.get_channel(config["leaderboard_channel"])
        ah = bot.guild.get_channel(config["auction_channel"])
        assert gym and lb and ah and "ɢʏᴍ" in gym.name and "ʟᴇᴀᴅᴇʀʙᴏᴀʀᴅ" in lb.name
        assert lb.given_overwrites[bot.guild.default_role].send_messages is False
        assert len(lb.messages) == 1 and "Leaderboard" in lb.messages[0].embed.title
        assert "Ash" in lb.messages[0].embed.fields[0].value

        await board.update(bot.guild)  # edits the same message
        assert len(lb.messages) == 1
        lb.messages.clear()
        guild_config.update(bot.guild.id, leaderboard_message=12345)  # message was deleted
        await board.update(bot.guild)
        assert len(lb.messages) == 1

        give(ash.id, "mewtwo", 100)
        await bot.run(ash, "gym challenge")
        assert battle.USER_SESSIONS[ash.id].channel is gym
        await battle.forfeit(ash.id)

        db.USERS[ash.id]["items"]["potion"] = 1
        db.USERS.save_item(ash.id)
        await bot.run(ash, "auction sell", starting_bid=5, item="potion")
        assert ah.messages and "Potion" in ah.messages[-1].embed.title

        # Hubs page: change and clear channels
        await bot.click(button(dash.view, "Hubs"), ash, dash)
        gym_select, lb_select, ah_select = selects(dash.view, discord.ui.ChannelSelect)
        await bot.select(gym_select, [], ash, dash)
        assert guild_config.get(bot.guild.id)["gym_channel"] is None
        await bot.select(selects(dash.view, discord.ui.ChannelSelect)[1], [bot.guild.general], ash, dash)
        assert "Leaderboard posted" in dash.embed.description
        assert bot.guild.general.messages[-1].embed.title.endswith("Leaderboard")
        await bot.click(button(dash.view, "Refresh Leaderboard"), ash, dash)
        assert "updated" in dash.embed.description

        # Removing Mew's channels clears the settings that pointed at them
        await bot.click(button(dash.view, "Channels"), ash, dash)
        i = await bot.click(button(dash.view, "Remove"), ash, dash)
        await bot.click(button(i.sent[0].view, "Delete"), ash, i.sent[0])
        config = guild_config.get(bot.guild.id)
        assert config["auction_channel"] is None and config["leaderboard_channel"] == bot.guild.general.id
    arun(go())


def test_every_channel_gets_a_guide(bot, ash):
    async def go():
        dash = (await bot.run(ash, "setup")).sent[0]
        await bot.click(button(dash.view, "Quick Setup"), ash, dash)
        await bot.click(button(dash.view, "Create"), ash, dash)
        assert "Posted a guide in 5 channel(s)" in dash.embed.description
        made = [c for c in bot.guild.text_channels if c is not bot.guild.general]
        assert len(made) == 6
        for channel in made:
            assert channel.messages and channel.messages[0].embed.description, channel.name
        titles = {c.messages[0].embed.title for c in made}
        assert {"🌿 Wild Pokémon appear here!", "⚔️ Battle Arena", "🏟️ Pokémon Gym", "💰 Auction House",
                "🌴 Welcome to your Pokémon adventure!"} <= titles
        gym = bot.guild.get_channel(guild_config.get(bot.guild.id)["gym_channel"])
        assert "Marisol" in gym.messages[0].embed.description

        # Running Quick Setup again doesn't post duplicates
        await bot.click(button(dash.view, "Quick Setup"), ash, dash)
        await bot.click(button(dash.view, "Create"), ash, dash)
        assert all(len([m for m in c.messages if m.embed]) == 1 for c in made)

        # Picking general as a second spawn channel, then Post Guides: new guide there, others refreshed
        wild = bot.guild.get_channel(guild_config.get(bot.guild.id)["spawn_channels"][0])
        await bot.select(selects(dash.view, discord.ui.ChannelSelect)[0], [wild, bot.guild.general], ash, dash)
        await bot.click(button(dash.view, "Post Guides"), ash, dash)
        assert "Posted guides in <#%d>" % bot.guild.general.id in dash.embed.description
        assert "Updated the guides" in dash.embed.description
        assert bot.guild.general.messages[-1].embed.title == "🌿 Wild Pokémon appear here!"
        assert len(wild.messages) == 1

        # A deleted guide is posted again
        arena = bot.guild.get_channel(guild_config.get(bot.guild.id)["battle_channel"])
        arena.messages.clear()
        guides = guild_config.get(bot.guild.id)["guides"]
        guild_config.update(bot.guild.id, guides={k: (424242 if k.startswith("arena") else v) for k, v in guides.items()})
        await bot.click(button(dash.view, "Post Guides"), ash, dash)
        assert arena.messages and arena.messages[0].embed.title == "⚔️ Battle Arena"
    arun(go())
