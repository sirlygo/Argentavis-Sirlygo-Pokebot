"""The /box PC and the /dex device, with shared and per-server profiles."""
import battle
import classes
import db
import guild_config
import users
from conftest import arun
from fakes import FakeInteraction, button, selects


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
        give(ash.id, "pikachu")
        give(ash.id, "raichu")
        i = await bot.run(ash, "dex", pokemon="pikachu")
        msg = i.sent[-1]
        assert msg.view is not None
        await bot.click(button(msg.view, "#0026"), ash, msg)
        await bot.click(button(msg.view, "✨ Shiny"), ash, msg)
        d = await bot.click(button(msg.view, "📄 All details"), ash, msg)
        assert "Raichu" in d.text()
    arun(go())


def _labels(view):
    return [getattr(item, "label", None) for item in view.children]


def test_dex_hides_unseen_pokemon_and_locks_data_until_caught(bot, ash):
    import embeds
    import slash_commands

    async def go():
        await bot.run(ash, "profile")
        pikachu, raichu, mew = (classes.Species.load_index(n) for n in ("pikachu", "raichu", "mew"))

        # Not come across: no name, no picture, no data, not even through /dex or autocomplete
        em = embeds.pokedex(pikachu, viewer_id=ash.id)
        assert "Pikachu" not in em.title and "?????" in em.title and not em.fields
        i = await bot.run(ash, "dex", pokemon="pikachu")
        assert "no Pokémon called" in i.text() and i.sent[-1].ephemeral
        i = await bot.run(ash, "dex", pokemon="25")  # browsing by number shows a blank entry
        msg = i.sent[-1]
        assert _labels(msg.view) == ["◀ #0024", "#0026 ▶"]
        inter = FakeInteraction(bot.client, ash, bot.guild, bot.guild.general)
        assert not await slash_commands.seen_species_autocomplete(inter, "pika")
        i = await bot.run(ash, "type", pokemon="pikachu")
        assert "mystery" in i.text()
        missing = embeds.dex_missing(ash).fields[0].value
        assert "Bulbasaur" not in missing and "?????" in missing

        # Seen: name, picture and types, but the entry stays locked
        users.mark_seen(ash.id, [pikachu])
        em = embeds.pokedex(pikachu, viewer_id=ash.id)
        assert "Pikachu" in em.title and "Catch it to unlock" in em.description and not em.fields
        msg = (await bot.run(ash, "dex", pokemon="pikachu")).sent[-1]
        assert "📄 All details" not in _labels(msg.view) and "Stats" not in _labels(msg.view)
        names = [c.name for c in await slash_commands.seen_species_autocomplete(inter, "pi")]
        assert names[0] == "Pikachu" and all(n.startswith("Pikachu") for n in names)  # its forms, nothing else

        # Caught: everything, and unseen evolutions stay hidden in the evolution tree
        give(ash.id, "pikachu")
        em = embeds.pokedex(pikachu, viewer_id=ash.id)
        assert em.fields and "Base Stats" in em.fields[0].name
        evolution = next(f.value for f in em.fields if f.name == "Evolution")
        assert "Raichu" not in evolution and "?????" in evolution and "Pichu" not in evolution
        msg = (await bot.run(ash, "dex", pokemon="pikachu")).sent[-1]
        assert {"📄 All details", "Stats", "Evolution"} <= set(_labels(msg.view))
        assert embeds.dex_state(ash.id, mew.pokedex_number) == "unseen"
        assert embeds.dex_state(ash.id, raichu.pokedex_number) == "unseen"
    arun(go())
