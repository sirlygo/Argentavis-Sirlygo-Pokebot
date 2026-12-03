"""Buttons keep working after a restart, and things expire on time."""
import random
import time

import battle
import classes
import db
import encounters
import persist
import trade
import users
from conftest import arun
from fakes import FakeClient, button


def give(uid, name, level=50):
    users.catch_pokemon(uid, classes.Individual(classes.Species.load_index(name), level=level), "ultraball")


def simulate_restart():
    """Forget everything that only lived in memory, like a fresh process would."""
    battle.ACTIVE_SESSIONS.clear()
    battle.USER_SESSIONS.clear()
    encounters.LIVE.clear()
    persist._TRACKED.clear()
    db.USERS.clear_cache()


async def restart(guild) -> FakeClient:
    simulate_restart()
    client = FakeClient([guild])
    await persist.restore_all(client)
    return client


def test_wild_pokemon_survives_restart(bot, ash):
    async def go():
        await bot.run(ash, "profile")
        db.USERS[ash.id]["items"]["ultraball"] = 50
        db.USERS.save_item(ash.id)
        msg = await encounters.new_encounter(bot.guild.general,
                                             classes.Individual(classes.Species.load_index("caterpie"), level=3))
        client = await restart(bot.guild)
        view = client.views[msg.id]
        assert view.mon.species.name == "Caterpie" and msg.id in encounters.LIVE
        for _ in range(40):
            if msg.view is None:
                break
            await bot.click(button(view, "Ultra Ball"), ash, msg)
        assert msg.embed.title == "CAUGHT!"
        assert any(p["species"] == 10 for p in db.USERS[ash.id]["pokemon"])
        assert not persist.load(encounters.KIND)
    arun(go())


def test_battle_survives_restart_mid_fight(bot, ash, gary):
    random.seed(11)

    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
            give(u.id, "garchomp")
            give(u.id, "blissey")
        chal = (await bot.run(ash, "battle", opponent=gary)).sent[0]
        await bot.click(button(chal.view, "Accept"), gary, chal)
        session = battle.USER_SESSIONS[ash.id]
        message = session.message
        # One turn before the restart
        for user in (ash, gary):
            i = await bot.click(button(message.view, "Fight"), user, message)
            await bot.click([b for b in i.sent[-1].view.children if not b.disabled][0], user, i.sent[-1])
        turn = session.engine.turn
        assert turn == 2

        client = await restart(bot.guild)
        restored = battle.USER_SESSIONS[ash.id]
        assert restored is not session and restored.engine.turn == turn
        view = client.views[message.id]
        for _ in range(300):
            if restored.finished:
                break
            for user, idx in ((ash, 0), (gary, 1)):
                if restored.finished or restored.modes[idx] == "ready":
                    continue
                if restored.modes[idx] == "forced_switch":
                    i = await bot.click(button(view, "Pokémon"), user, message)
                else:
                    i = await bot.click(button(view, "Fight"), user, message)
                options = [b for b in i.sent[-1].view.children if not b.disabled]
                await bot.click(options[0], user, i.sent[-1])
        assert restored.finished
        assert message.embed.title == "Battle Results"
        assert db.USERS[ash.id]["battles"]
        assert not persist.load(battle.KIND)
    arun(go())


def test_challenge_and_trade_survive_restart(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
            give(u.id, "pikachu")
            give(u.id, "eevee")
        chal = (await bot.run(ash, "battle", opponent=gary)).sent[0]
        offer = (await bot.run(ash, "trade", partner=gary, pokemon=1)).sent[0]
        client = await restart(bot.guild)

        await bot.click(button(client.views[chal.id], "Accept"), gary, chal)
        assert battle.user_in_battle(gary.id)
        await battle.forfeit(gary.id)

        view = client.views[offer.id]
        assert isinstance(view, trade.TradeSession)
        i = await bot.click(button(view, "Offer"), gary, offer)
        await bot.submit_modal(i.response.modal, gary, offer, pokemon="2", bp="0")
        await bot.click(button(view, "Confirm"), ash, offer)
        await bot.click(button(view, "Confirm"), gary, offer)
        assert offer.embed.title == "🔁 Trade complete!"
    arun(go())


def test_things_expire(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
            give(u.id, "pikachu")
        wild = await encounters.new_encounter(bot.guild.general)
        chal = (await bot.run(ash, "battle", opponent=gary)).sent[0]
        offer = (await bot.run(ash, "trade", partner=gary)).sent[0]
        await persist.sweep(time.time() + 60)
        assert wild.view is not None  # nothing is due yet
        await persist.sweep(time.time() + 3600)
        assert wild.embed.title == "IT GOT AWAY"
        assert chal.content == "The challenge expired."
        assert offer.embed.title == "🔁 Trade expired"
        assert not persist.tracked()
        assert not any(persist.load(k) for k in (encounters.KIND, battle.CHALLENGE_KIND, trade.KIND))
    arun(go())


def test_idle_battle_times_out(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
            give(u.id, "pikachu")
        chal = (await bot.run(ash, "battle", opponent=gary)).sent[0]
        await bot.click(button(chal.view, "Accept"), gary, chal)
        session = battle.USER_SESSIONS[ash.id]
        i = await bot.click(button(session.message.view, "Fight"), ash, session.message)
        await bot.click(i.sent[-1].view.children[0], ash, i.sent[-1])
        await persist.sweep(time.time() + battle.IDLE_TIMEOUT + 5)
        assert session.finished
        assert session.result.timed_out and session.result.winner == 0  # Gary never moved
    arun(go())


def test_unreadable_saved_state_is_dropped(bot):
    async def go():
        db.connection().execute(
            "INSERT INTO live_views (kind, message_id, channel_id, data, updated) VALUES (?, ?, ?, ?, ?)",
            (encounters.KIND, 1, 2, b"not a pickle", 0))
        client = FakeClient([bot.guild])
        assert await persist.restore_all(client) == 0
        assert not persist.load(encounters.KIND)
    arun(go())
