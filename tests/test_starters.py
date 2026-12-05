"""Choosing a starter: any starter from any region, once, on a fresh profile."""
import classes
import db
import starters
import users
from conftest import arun
from fakes import button, selects


def test_every_starter_exists():
    assert len(starters.ALL_STARTERS) == 29  # 3 for each of 9 regions, plus Pikachu and Eevee
    for name in starters.ALL_STARTERS:
        assert classes.Species.load_index(name) is not None, name


def test_pick_a_starter_from_any_region_once(bot, ash, gary):
    async def go():
        i = await bot.run(ash, "profile")
        assert "/starter" in i.text()
        msg = (await bot.run(ash, "starter")).sent[0]
        assert msg.ephemeral and "Kanto" in msg.embed.title

        i = await bot.click(button(msg.view, "Bulbasaur"), gary, msg)
        assert "your own starter" in i.text()

        await bot.select(selects(msg.view)[0], ["paldea"], ash, msg)
        assert "Paldea" in msg.embed.title
        await bot.click(button(msg.view, "Fuecoco"), ash, msg)
        assert msg.embed.title == "Choose Fuecoco?" and not msg.embed.fields  # no stats before it's yours
        await bot.click(button(msg.view, "Back"), ash, msg)
        await bot.click(button(msg.view, "Quaxly"), ash, msg)
        await bot.click(button(msg.view, "Choose Quaxly"), ash, msg)
        assert "You chose Quaxly" in msg.embed.title

        party = users.get_party_members(ash.id)
        assert [m.species.name for m in party] == ["Quaxly"] and party[0].level == starters.STARTER_LEVEL
        assert db.USERS[ash.id]["starter"] == "Quaxly"
        assert classes.Species.load_index("quaxly").pokedex_number in db.USERS[ash.id]["dex_caught"]

        # Only once
        i = await bot.run(ash, "starter")
        assert "already started" in i.text()
        assert starters.choose(ash.id, "Pikachu") is None
        i = await bot.run(ash, "profile")
        assert "/starter" not in (i.text() or "")
    arun(go())


def test_players_who_already_have_pokemon_cant_pick(bot, ash):
    async def go():
        await bot.run(ash, "profile")
        users.catch_pokemon(ash.id, classes.Individual(classes.Species.load_index("rattata"), level=3), "pokeball")
        assert not starters.can_choose(ash.id)
        i = await bot.run(ash, "starter")
        assert "already started" in i.text()
    arun(go())
