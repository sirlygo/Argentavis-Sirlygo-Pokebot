"""Trading Pokémon and BP, including trade evolutions."""
import battle
import classes
import db
import users
from conftest import arun
from fakes import button


def give(uid, name, level=30, **kw):
    users.catch_pokemon(uid, classes.Individual(classes.Species.load_index(name), level=level, **kw), "pokeball")


def species_of(uid):
    return [classes.Individual.from_dict(p).species.name for p in db.USERS[uid]["pokemon"]]


async def open_trade(bot, a, b, **kw):
    return (await bot.run(a, "trade", partner=b, **kw)).sent[0]


async def offer(bot, msg, user, pokemon="", bp=""):
    i = await bot.click(button(msg.view, "Offer"), user, msg)
    return await bot.submit_modal(i.response.modal, user, msg, pokemon=pokemon, bp=bp)


def test_basic_trade_with_bp(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
        give(ash.id, "pikachu")
        give(ash.id, "bulbasaur")
        give(gary.id, "squirtle")
        db.USERS[gary.id]["bp"] = 100
        msg = await open_trade(bot, ash, gary, pokemon=1)
        await offer(bot, msg, gary, pokemon="Squirtle", bp="40")
        await bot.click(button(msg.view, "Confirm"), ash, msg)
        await offer(bot, msg, gary, pokemon="Squirtle", bp="50")  # changing the offer clears confirmations
        assert "✅" not in msg.embed.fields[0].name
        await bot.click(button(msg.view, "Confirm"), ash, msg)
        await bot.click(button(msg.view, "Confirm"), gary, msg)
        assert msg.embed.title == "🔁 Trade complete!"
        assert species_of(ash.id) == ["Bulbasaur", "Squirtle"]
        assert species_of(gary.id) == ["Pikachu"]
        assert db.USERS[ash.id]["bp"] == 50 and db.USERS[gary.id]["bp"] == 50
        assert 25 in db.USERS[gary.id]["dex_caught"]
    arun(go())


def test_trade_evolutions(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
        give(ash.id, "kadabra")
        give(ash.id, "onix", held_item="metalcoat")
        give(ash.id, "karrablast")
        give(gary.id, "machop")
        give(gary.id, "shelmet")
        give(gary.id, "haunter")

        msg = await open_trade(bot, ash, gary, pokemon=1)       # Kadabra for Machop
        await offer(bot, msg, gary, pokemon="1")
        await bot.click(button(msg.view, "Confirm"), ash, msg)
        await bot.click(button(msg.view, "Confirm"), gary, msg)
        assert "Alakazam" in species_of(gary.id)

        msg = await open_trade(bot, ash, gary, pokemon=1)       # Onix holding Metal Coat for Haunter
        await offer(bot, msg, gary, pokemon="Haunter")
        await bot.click(button(msg.view, "Confirm"), gary, msg)
        await bot.click(button(msg.view, "Confirm"), ash, msg)
        assert "Steelix" in species_of(gary.id) and "Gengar" in species_of(ash.id)
        steelix = next(p for p in db.USERS[gary.id]["pokemon"] if p["species"] == 208)
        assert steelix["item"] == ""  # the Metal Coat was used up

        karra = species_of(ash.id).index("Karrablast") + 1
        msg = await open_trade(bot, ash, gary, pokemon=karra)  # Karrablast for Shelmet: both evolve
        await offer(bot, msg, gary, pokemon="Shelmet")
        await bot.click(button(msg.view, "Confirm"), gary, msg)
        await bot.click(button(msg.view, "Confirm"), ash, msg)
        assert "Escavalier" in species_of(gary.id) and "Accelgor" in species_of(ash.id)
    arun(go())


def test_trade_rules(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
        give(ash.id, "pikachu")
        give(gary.id, "eevee")
        i = await bot.run(ash, "trade", partner=ash)
        assert "yourself" in i.text()

        msg = await open_trade(bot, ash, gary, pokemon=1)       # Ash's only Pokémon, nothing back
        await bot.click(button(msg.view, "Confirm"), ash, msg)
        await bot.click(button(msg.view, "Confirm"), gary, msg)
        assert "last Pokémon" in msg.embed.description
        assert species_of(ash.id) == ["Pikachu"]

        i = await offer(bot, msg, gary, bp="999999")
        assert "only have" in i.text()

        stranger_click = await bot.click(button(msg.view, "Confirm"), users_stranger(), msg)
        assert "isn't yours" in stranger_click.text()

        await bot.click(button(msg.view, "Cancel"), gary, msg)
        assert msg.embed.title == "🔁 Trade cancelled"
    arun(go())


def test_cannot_trade_during_battle(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
            give(u.id, "pikachu")
            give(u.id, "eevee")
        msg = await open_trade(bot, ash, gary, pokemon=1)
        await offer(bot, msg, gary, pokemon="1")
        chal = (await bot.run(ash, "battle", opponent=gary)).sent[0]
        await bot.click(button(chal.view, "Accept"), gary, chal)
        await bot.click(button(msg.view, "Confirm"), ash, msg)
        await bot.click(button(msg.view, "Confirm"), gary, msg)
        assert "in a battle" in msg.embed.description
        await battle.forfeit(ash.id)
    arun(go())


def users_stranger():
    from fakes import FakeMember
    return FakeMember(333, "Misty")
