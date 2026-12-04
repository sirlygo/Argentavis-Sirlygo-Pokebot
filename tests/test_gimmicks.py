"""Mega Evolution, Primal Reversion, Z-Moves, Terastallizing and the battle picture."""
import random

import battle
import battle_engine as be
import classes
import db
import users
from conftest import arun
from fakes import button


def mon(name, level=80, item=None, moves=None, tera=None):
    return classes.Individual(classes.Species.load_index(name), level=level, held_item=item, moveset=moves,
                              tera_type=tera, shiny=False)


def engine(a, b, battle_type="trainer"):
    e = be.BattleEngine(be.Side("Ash", 1, a), be.Side("Gary", 2, b), battle_type)
    e.start()
    return e


def test_mega_evolution_changes_stats_ability_and_only_once():
    random.seed(1)
    e = engine([mon("charizard", item="charizarditey", moves=["flamethrower", "airslash"]),
                mon("lucario", item="lucarionite", moves=["aurasphere"])],
               [mon("blissey", moves=["softboiled"])])
    zard = e.sides[0].active
    before = dict(zard.stats)
    assert "mega" in e.gimmick_options(0)
    log = e.run_turn({0: be.Action("move", move_id="flamethrower", gimmick="mega"),
                      1: be.Action("move", move_id="softboiled")})
    assert any("Mega Evolved into **Mega Charizard Y**" in line for line in log)
    assert zard.ability == "Drought" and e.weather == "sun"
    assert zard.stats["spa"] > before["spa"] and zard.stats["hp"] == before["hp"]
    assert zard.display().startswith("Mega Charizard Y")
    assert zard.individual.species.name == "Charizard"  # the saved Pokémon doesn't change
    e.run_turn({0: be.Action("switch", slot=1), 1: be.Action("move", move_id="softboiled")})
    assert "mega" not in e.gimmick_options(0)  # one Mega Evolution per battle
    assert zard.form is not None  # stays Mega after switching out


def test_mega_stone_must_match_and_cant_be_knocked_off():
    e = engine([mon("charizard", item="lucarionite", moves=["flamethrower"])],
               [mon("weavile", moves=["knockoff"])])
    assert "mega" not in e.gimmick_options(0)
    e2 = engine([mon("lucario", item="lucarionite", moves=["aurasphere"])], [mon("weavile", moves=["knockoff"])])
    random.seed(3)
    e2.run_turn({0: be.Action("move", move_id="aurasphere"), 1: be.Action("move", move_id="knockoff")})
    assert e2.sides[0].active.item == "lucarionite"


def test_primal_reversion_on_entry():
    e = engine([mon("pikachu", moves=["thunderbolt"])], [mon("groudon", item="redorb", moves=["earthquake"])])
    groudon = e.sides[1].active
    assert groudon.form is not None and groudon.ability == "Desolate Land" and e.weather == "sun"
    assert "Fire" in groudon.types and "mega" not in e.gimmick_options(1)


def test_z_move_power_protect_and_once_per_battle():
    assert be.z_power(classes.dex.get_move("outrage")) == 190
    assert be.z_power(classes.dex.get_move("tackle")) == 100
    assert be.z_move(classes.dex.get_move("flamethrower"))["name"] == "Inferno Overdrive"
    random.seed(4)
    e = engine([mon("garchomp", item="dragoniumz", moves=["outrage", "earthquake"])],
               [mon("blissey", level=100, moves=["protect", "softboiled"])])
    assert e.z_moves(0) == ["outrage"]
    blissey = e.sides[1].active
    log = e.run_turn({0: be.Action("move", move_id="outrage", gimmick="z"), 1: be.Action("move", move_id="protect")})
    assert any("Devastating Drake" in line for line in log)
    assert any("couldn't fully protect" in line for line in log)
    assert 0 < blissey.hp < blissey.max_hp
    assert e.gimmick_options(0) == []  # gimmick used: no Tera for this Pokémon either


def test_terastallizing_types_and_stab():
    e = engine([mon("pikachu", moves=["thunderbolt", "surf"], tera="Water")], [mon("snorlax", moves=["rest"])])
    pika = e.sides[0].active
    assert e.stab(pika, "Electric") == 1.5 and e.stab(pika, "Water") == 1.0
    e.run_turn({0: be.Action("move", move_id="surf", gimmick="tera"), 1: be.Action("move", move_id="rest")})
    assert pika.terastallized and pika.types == ["Water"]
    assert e.stab(pika, "Water") == 1.5 and e.stab(pika, "Electric") == 1.5  # keeps its original STAB
    e2 = engine([mon("charizard", moves=["flamethrower"], tera="Fire")], [mon("snorlax", moves=["rest"])])
    e2.run_turn({0: be.Action("move", move_id="flamethrower", gimmick="tera"), 1: be.Action("move", move_id="rest")})
    assert e2.stab(e2.sides[0].active, "Fire") == 2.0  # Tera into its own type


def test_gym_ace_mega_evolves():
    import gyms
    random.seed(5)
    kaito = next(g for g in gyms.GYMS if g.key == "kaito")
    team = gyms.build_team(kaito)
    lucario = next(m for m in team if m.species.name == "Lucario")
    assert lucario.held_item == "lucarionite" and lucario.tera_type == "Fighting"
    e = be.BattleEngine(be.Side("Ash", 1, [mon("snorlax", level=100, moves=["rest"])]),
                        be.Side("Kaito", None, [lucario]))
    e.start()
    action = e.choose_ai_action(1)
    assert action.gimmick == "mega"


def test_battle_buttons_picture_and_gimmick_toggles(bot, ash, gary):
    random.seed(6)

    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
        users.catch_pokemon(ash.id, mon("charizard", 60, "charizarditex", ["flareblitz", "dragonclaw"]), "ultraball")
        users.catch_pokemon(gary.id, mon("snorlax", 60, None, ["bodyslam", "rest"]), "ultraball")
        chal = (await bot.run(ash, "battle", opponent=gary)).sent[0]
        await bot.click(button(chal.view, "Accept"), gary, chal)
        session = battle.USER_SESSIONS[ash.id]
        msg = session.message
        assert msg.files and msg.files[0].filename == "battle.png"
        assert msg.embed.image.url == "attachment://battle.png"

        i = await bot.click(button(msg.view, "Fight"), ash, msg)
        menu = i.sent[-1]
        assert "Mega Evolve" in i.text()
        labels = [b.label for b in menu.view.children]
        assert "Mega Evolve" in labels and "Terastallize: Fire" in labels
        await bot.click(button(menu.view, "Mega Evolve"), ash, menu)
        assert button(menu.view, "✓ Mega Evolve")
        await bot.click(button(menu.view, "Dragon Claw"), ash, menu)
        i = await bot.click(button(msg.view, "Fight"), gary, msg)
        await bot.click(button(i.sent[-1].view, "Rest"), gary, i.sent[-1])
        assert "Mega Charizard X" in msg.embed.fields[0].value
        assert msg.files and msg.files[0].filename == "battle.png"
        await battle.forfeit(gary.id)
        assert msg.files == []  # the results don't keep the picture
        saved = classes.Individual.from_dict(db.USERS[ash.id]["pokemon"][0])
        assert saved.species.name == "Charizard" and saved.held_item == "charizarditex"
    arun(go())


def test_z_toggle_shows_z_names(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
        users.catch_pokemon(ash.id, mon("pikachu", 50, "electriumz", ["thunderbolt", "quickattack"]), "ultraball")
        users.catch_pokemon(gary.id, mon("snorlax", 50, None, ["rest"]), "ultraball")
        chal = (await bot.run(ash, "battle", opponent=gary)).sent[0]
        await bot.click(button(chal.view, "Accept"), gary, chal)
        msg = battle.USER_SESSIONS[ash.id].message
        menu = (await bot.click(button(msg.view, "Fight"), ash, msg)).sent[-1]
        await bot.click(button(menu.view, "Z-Move"), ash, menu)
        z = button(menu.view, "Gigavolt Havoc")
        assert not z.disabled and button(menu.view, "Quick Attack").disabled
        await battle.forfeit(ash.id)
    arun(go())


def test_teratype_command_and_holding_rules(bot, ash):
    async def go():
        await bot.run(ash, "profile")
        users.catch_pokemon(ash.id, mon("pikachu", 20), "pokeball")
        i = await bot.run(ash, "teratype", pokemon=1, tera_type=type("C", (), {"value": "Water"})())
        assert "Tera Shard" in i.text()
        db.USERS[ash.id]["items"]["terashard"] = 1
        db.USERS[ash.id]["items"]["charizarditex"] = 1
        db.USERS.save_item(ash.id)
        await bot.run(ash, "teratype", pokemon=1, tera_type=type("C", (), {"value": "Water"})())
        saved = classes.Individual.from_dict(db.USERS[ash.id]["pokemon"][0])
        assert saved.tera_type == "Water" and db.USERS[ash.id]["items"]["terashard"] == 0
        assert "Tera Type" in (await bot.run(ash, "summary", pokemon=1)).text()
        i = await bot.run(ash, "hold", pokemon=1, item="charizarditex")
        assert "Only Charizard can use it" in i.text()
    arun(go())


def test_new_shop_pages_fit_discord_limits(bot, ash):
    async def go():
        await bot.run(ash, "profile")
        for cat in ("mega", "zcrystal"):
            text = (await bot.run(ash, "shop", category=type("C", (), {"value": cat})())).text()
            assert "Charizardite X" in text or "Firium Z" in text
        db.USERS[ash.id]["bp"] = 5000
        db.USERS.save_item(ash.id)
        await bot.run(ash, "buy", item="garchompite")
        assert db.USERS[ash.id]["items"]["garchompite"] == 1
    arun(go())


def test_failed_sprite_downloads_are_not_retried_every_turn(bot, ash, gary, monkeypatch):
    import dex_view
    calls = []

    async def failing(url):
        calls.append(url)
        return None
    monkeypatch.setattr(dex_view, "_download", failing)

    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
            users.catch_pokemon(u.id, mon("snorlax", 50, None, ["rest", "bodyslam"]), "ultraball")
        chal = (await bot.run(ash, "battle", opponent=gary)).sent[0]
        await bot.click(button(chal.view, "Accept"), gary, chal)
        msg = battle.USER_SESSIONS[ash.id].message
        for _ in range(3):
            for u in (ash, gary):
                i = await bot.click(button(msg.view, "Fight"), u, msg)
                await bot.click(button(i.sent[-1].view, "Rest"), u, i.sent[-1])
        assert len(calls) == 1  # both sides are Snorlax: one failed download, then skipped
        assert msg.files  # still drawn, with a placeholder
        await battle.forfeit(ash.id)
    arun(go())
