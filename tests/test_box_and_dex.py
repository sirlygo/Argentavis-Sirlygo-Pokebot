"""The /box PC and the /dex device, with shared and per-server profiles."""
import battle
import classes
import db
import guild_config
import users
from conftest import arun
from fakes import button, selects


def give(uid, name, level=20, **kw):
    users.catch_pokemon(uid, classes.Individual(classes.Species.load_index(name), level=level, **kw), "pokeball")


def party_species(uid):
    return [m.species.name for m in users.get_party_members(uid)]


def test_box_swaps_party_and_respects_scope(bot, ash, gary):
    async def go():
        await bot.run(ash, "profile")
        for name in ("pikachu", "eevee", "bulbasaur"):
            give(ash.id, name)
        msg = (await bot.run(ash, "box")).sent[0]
        assert msg.ephemeral and "Pikachu" in msg.embed.description

        i = await bot.click(button(msg.view, "Summary"), gary, msg)
        assert "not your box" in i.text()

        pick = selects(msg.view)[0]
        bulba = next(o.value for o in pick.options if "Bulbasaur" in o.label)
        await bot.select(pick, [bulba], ash, msg)
        await bot.click(button(msg.view, "Make leader"), ash, msg)
        assert party_species(ash.id)[0] == "Bulbasaur"

        # With separate profiles the box shows this server's Pokémon only
        guild_config.update(bot.guild.id, separate_profiles=True)
        await bot.run(ash, "profile")
        give(ash.id, "charmander")
        msg = (await bot.run(ash, "box")).sent[0]
        assert "Charmander" in msg.embed.description and "Pikachu" not in msg.embed.description
        guild_config.update(bot.guild.id, separate_profiles=False)
        db.set_scope(db.GLOBAL_SCOPE)
        assert party_species(ash.id)[0] == "Bulbasaur"
    arun(go())


def test_dex_device_buttons(bot, ash):
    async def go():
        await bot.run(ash, "profile")
        i = await bot.run(ash, "dex", pokemon="pikachu")
        msg = i.sent[-1]
        assert msg.view is not None
        await bot.click(button(msg.view, "#0026"), ash, msg)
        await bot.click(button(msg.view, "✨ Shiny"), ash, msg)
        d = await bot.click(button(msg.view, "📄 All details"), ash, msg)
        assert "Raichu" in d.text()
    arun(go())
