"""Every slash command, autocomplete and the main button flows."""
import random

import discord
from discord import app_commands

import battle
import classes
import db
import encounters
import guild_config
import main
import slash_commands
import users
from conftest import arun
from fakes import FakeInteraction, FakeMember, button

C = app_commands.Choice


def give(uid, name, level=50, **kw):
    users.catch_pokemon(uid, classes.Individual(classes.Species.load_index(name), level=level, **kw), "ultraball")


async def setup_trainers(bot, ash, gary):
    for u in (ash, gary):
        await bot.run(u, "profile")
        db.USERS[u.id]["bp"] = 5000
        for n in ("charizard", "garchomp", "gengar", "blissey"):
            give(u.id, n)
    give(ash.id, "eevee", 10)


def test_every_command_runs(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
            db.USERS[u.id]["bp"] = 5000
            for n in ("charizard", "garchomp", "gengar", "blissey"):
                give(u.id, n)
        give(ash.id, "eevee", 10)
        cases = [
            ("help", {}), ("dev", {}), ("profile", {"trainer": gary}), ("dex", {}),
            ("dex", {"pokemon": "charizard", "shiny": True}), ("dex", {"pokemon": "151"}), ("dex", {"pokemon": "9999"}),
            ("dex", {"pokemon": "pikachuu"}), ("dex", {"pokemon": "Vulpix-Alola"}),
            ("dexmissing", {"generation": 1, "page": 2}), ("move", {"name": "Flamethrower"}), ("move", {"name": "zzzz"}),
            ("ability", {"name": "Levitate"}), ("type", {"type1": C(name="Fire", value="Fire")}),
            ("type", {"type1": C(name="Water", value="Water"), "type2": C(name="Ground", value="Ground")}),
            ("type", {"pokemon": "gyarados"}), ("type", {}),
            ("summary", {}), ("summary", {"pokemon": 3}), ("summary", {"pokemon": 99}), ("box", {}),
            ("party view", {}), ("party add", {"pokemon": 5}), ("party remove", {"slot": 5}),
            ("party swap", {"slot_a": 1, "slot_b": 2}), ("party swap", {"slot_a": 1, "slot_b": 6}), ("party auto", {}),
            ("train", {"slot": 1, "stat": C(name="Speed", value="speed"), "sessions": 3}),
            ("moves", {"pokemon": 1}), ("learn", {"pokemon": 1, "move": "earthquake"}),
            ("learn", {"pokemon": 1, "move": "earthquake", "forget_slot": 2}),
            ("learn", {"pokemon": 1, "move": "surf", "forget_slot": 2}),
            ("buy", {"item": "firestone"}), ("buy", {"item": "ultra ball", "quantity": 3}), ("buy", {"item": "zzz"}),
            ("buy", {"item": "leftovers"}), ("buy", {"item": "sitrus berry", "quantity": 2}), ("bag", {}),
            ("hold", {"pokemon": 1, "item": "leftovers"}), ("hold", {"pokemon": 1, "item": "sitrusberry"}),
            ("hold", {"pokemon": 2, "item": "ultraball"}), ("summary", {"pokemon": 1}), ("takeitem", {"pokemon": 1}),
            ("takeitem", {"pokemon": 1}),
            ("evolve", {"pokemon": 5}), ("evolve", {"pokemon": 5, "item": "firestone"}), ("evolve", {"pokemon": 1}),
            ("nickname", {"pokemon": 1, "name": "Blaze"}), ("nickname", {"pokemon": 1}), ("release", {"pokemon": 4}),
            ("release", {"pokemon": 4, "confirm": True}),
            ("shop", {}), ("shop", {"category": C(name="Evolution items", value="evolution")}),
            ("shop", {"category": C(name="Held items", value="held")}),
            ("shop", {"category": C(name="Berries", value="berry")}),
            ("daily", {}), ("daily", {}), ("quests", {}), ("gym list", {}),
            ("leaderboard", {"board": C(name="dex", value="dex")}), ("leaderboard", {}),
            ("leaderboard", {"board": C(name="ranked", value="ranked")}),
            ("leaderboard", {"board": C(name="badges", value="badges")}),
            ("roll", {"dice": "3d6"}), ("roll", {"dice": "banana"}), ("forfeit", {}), ("battle", {"opponent": ash}),
        ]
        for path, kw in cases:
            if path == "daily" and not db.USERS[ash.id].get("daily"):  # before /daily adds a random berry
                bag = db.USERS[ash.id]["items"]
                assert bag.get("leftovers") == 1 and bag.get("sitrusberry") == 2  # swapped back into the bag
            inter = await bot.run(ash, path, **kw)
            assert inter.sent, f"/{path} sent nothing"

        inter = FakeInteraction(bot.client, ash, bot.guild, bot.guild.general, pokemon=1)
        assert [c.name for c in await slash_commands.species_autocomplete(inter, "char")]
        assert await slash_commands.collection_autocomplete(inter, "")
        assert await slash_commands.learnable_autocomplete(inter, "fl")
        assert await slash_commands.item_autocomplete(inter, "stone")
        assert [c.value for c in await slash_commands.holdable_autocomplete(inter, "")]
    arun(go())


def test_command_payloads_are_valid():
    for command in main.client.tree.get_commands():
        payload = command.to_dict(main.client.tree)
        assert 1 <= len(payload["name"]) <= 32
        assert 1 <= len(payload["description"]) <= 100
        for option in payload.get("options", []):
            assert 1 <= len(option["description"]) <= 100
            for sub in option.get("options", []):
                assert 1 <= len(sub["description"]) <= 100


def test_trainer_battle_with_buttons(bot, ash, gary):
    random.seed(4)

    async def go():
        await setup_trainers(bot, ash, gary)
        db.USERS[ash.id]["pokemon"][0]["item"] = "choiceband"
        inter = await bot.run(ash, "battle", opponent=gary, level=C(name="50", value=50))
        chal = inter.sent[0]
        await bot.click(button(chal.view, "Accept"), ash, chal)
        assert battle.USER_SESSIONS.get(ash.id) is None  # only the opponent can accept
        await bot.click(button(chal.view, "Accept"), gary, chal)
        session = battle.USER_SESSIONS[ash.id]
        message = session.message
        stranger = FakeMember(333, "Misty")
        i = await bot.click(button(message.view, "Fight"), stranger, message)
        assert "isn't your battle" in i.text()
        for _ in range(400):
            if session.finished:
                break
            for user, idx in ((ash, 0), (gary, 1)):
                if session.finished or session.modes[idx] == "ready":
                    continue
                if session.modes[idx] == "forced_switch" or random.random() < 0.08:
                    i = await bot.click(button(message.view, "Pokémon"), user, message)
                    menu = i.sent[-1]
                    if menu.view:
                        options = [b for b in menu.view.children if not b.disabled]
                        if options:
                            await bot.click(random.choice(options), user, menu)
                    continue
                i = await bot.click(button(message.view, "Fight"), user, message)
                menu = i.sent[-1]
                options = [b for b in menu.view.children if not b.disabled]
                await bot.click(random.choice(options), user, menu)
        assert session.finished
        assert message.embed.title == "Battle Results"
        # Held items are kept after battles between players.
        assert db.USERS[ash.id]["pokemon"][0]["item"] == "choiceband"
    arun(go())


def test_wild_battle_catch_run_and_direct_catch(bot, ash, gary):
    random.seed(5)

    async def go():
        await setup_trainers(bot, ash, gary)
        wild = classes.Individual(classes.Species.load_index("rattata"), level=3, held_item="oranberry")
        msg = await encounters.new_encounter(bot.guild.general, wild)
        await bot.click(button(msg.view, "Battle"), ash, msg)
        session = battle.USER_SESSIONS[ash.id]
        message = session.message
        db.USERS[ash.id]["items"]["pokeball"] = 50
        for _ in range(60):
            if session.finished:
                break
            if session.modes[0] == "forced_switch":
                i = await bot.click(button(message.view, "Pokémon"), ash, message)
                await bot.click([b for b in i.sent[-1].view.children if not b.disabled][0], ash, i.sent[-1])
                continue
            i = await bot.click(button(message.view, "Bag"), ash, message)
            await bot.select(i.sent[-1].view.children[0], ["pokeball"], ash, i.sent[-1])
        assert session.finished

        msg = await encounters.new_encounter(bot.guild.general, classes.Individual(classes.Species.load_index("pidgey"), level=3))
        await bot.click(button(msg.view, "Battle"), gary, msg)
        session = battle.USER_SESSIONS[gary.id]
        for _ in range(15):
            if session.finished:
                break
            await bot.click(button(session.message.view, "Run"), gary, session.message)
        assert session.finished

        db.USERS[gary.id]["items"]["ultraball"] = 40
        msg = await encounters.new_encounter(bot.guild.general, classes.Individual(classes.Species.load_index("caterpie"), level=3))
        for _ in range(40):
            if msg.view is None:
                break
            await bot.click(button(msg.view, "Ultra Ball"), gary, msg)
        assert msg.embed.title == "CAUGHT!"
        assert msg.id not in encounters.LIVE
    arun(go())


def test_forfeit_and_decline(bot, ash, gary):
    async def go():
        await setup_trainers(bot, ash, gary)
        chal = (await bot.run(ash, "battle", opponent=gary)).sent[0]
        await bot.click(button(chal.view, "Accept"), gary, chal)
        session = battle.USER_SESSIONS[ash.id]
        i = await bot.click(button(session.message.view, "Forfeit"), gary, session.message)
        await bot.click(button(i.sent[-1].view, "Yes"), gary, i.sent[-1])
        assert session.finished and not battle.user_in_battle(ash.id)
        assert session.result.winner == 0

        chal = (await bot.run(ash, "battle", opponent=gary)).sent[0]
        await bot.click(button(chal.view, "Decline"), gary, chal)
        assert "declined" in chal.content
    arun(go())


def test_chatting_gives_bp_quests_and_spawns_with_cooldown(bot, ash, gary):
    async def go():
        await bot.run(gary, "profile")
        before = db.USERS[gary.id]["bp"]
        guild_config.update(bot.guild.id, spawn_rate="very_frequent", spawn_cooldown=0, bp_per_message=2)

        class Message:
            pass

        random.seed(1)
        for _ in range(40):
            m = Message()
            m.author, m.guild, m.channel = gary, bot.guild, bot.guild.general
            await main.on_message(m)
        assert db.USERS[gary.id]["bp"] - before == 80
        spawned = [m for m in bot.guild.general.messages if m.embed and "ENCOUNTER" in m.embed.title]
        assert spawned

        guild_config.update(bot.guild.id, spawn_cooldown=1800)
        encounters._last_spawn.clear()
        bot.guild.general.messages.clear()
        for _ in range(60):
            m = Message()
            m.author, m.guild, m.channel = gary, bot.guild, bot.guild.general
            await main.on_message(m)
        spawned = [m for m in bot.guild.general.messages if m.embed and "ENCOUNTER" in m.embed.title]
        assert len(spawned) == 1  # the cooldown stops a second spawn
    arun(go())


def test_admin_commands_respect_profile_mode(bot, ash, gary):
    async def go():
        slash_commands.BOT_OWNERS.discard(ash.id)
        await bot.run(ash, "profile")
        i = await bot.run(ash, "admin givebp", trainer=gary, amount=50)
        assert "Only bot owners" in i.text()
        guild_config.update(bot.guild.id, separate_profiles=True)
        i = await bot.run(ash, "admin givebp", trainer=gary, amount=50)
        assert "now has 50 BP" in i.text()
        i = await bot.run(gary, "admin givebp", trainer=gary, amount=50)  # not an admin
        assert "Only bot owners" in i.text()
        await bot.run(ash, "admin givepokemon", trainer=gary, pokemon="rayquaza", level=70, shiny=True)
        await bot.run(ash, "admin giveitem", trainer=gary, item="linkingcord", quantity=2)
        i = await bot.run(ash, "admin spawn", pokemon="mew", shiny=True)
        assert "Spawned" in i.text()
        i = await bot.run(ash, "admin spawn")
        assert "Spawned" in i.text()
    arun(go())


def test_egg_timer(bot, ash):
    async def go():
        i = await bot.run(ash, "egg", seconds=2)
        assert i.sent
    arun(go())


def test_invite_link(bot, ash):
    import urllib.parse

    async def go():
        bot.client.application_id = 424242
        msg = (await bot.run(ash, "invite")).sent[0]
        assert msg.ephemeral and "/setup" in msg.embed.description
        url = msg.view.children[0].url
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        assert query["client_id"] == ["424242"]
        assert set(query["scope"][0].split()) == {"bot", "applications.commands"}
        perms = discord.Permissions(int(query["permissions"][0]))
        assert perms.send_messages and perms.manage_channels and perms.attach_files and not perms.administrator
    arun(go())
