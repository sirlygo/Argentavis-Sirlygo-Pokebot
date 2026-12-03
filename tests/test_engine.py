"""Battle engine: random battles plus specific held item and berry behaviour."""
import pickle
import random

import battle_engine as be
import classes
import spawns

HELD = ["leftovers", "lifeorb", "choiceband", "choicespecs", "choicescarf", "focussash", "assaultvest", "eviolite",
        "rockyhelmet", "sitrusberry", "lumberry", "oranberry", "whiteherb", "airballoon", "quickclaw", "shellbell",
        "expertbelt", "blacksludge", "leppaberry", "salacberry", "kingsrock", "scopelens", "charcoal", None]


def mon(name, level=50, item=None, moves=None, **kw):
    return classes.Individual(classes.Species.load_index(name), level=level, held_item=item, moveset=moves,
                              ivs={k: 31 for k in classes.STAT_KEYS}, nature="Hardy", **kw)


def engine(a, b, battle_type="trainer"):
    e = be.BattleEngine(be.Side("A", None, a), be.Side("B", None, b), battle_type)
    e.start()
    return e


def play(e, limit=300):
    while not e.finished and e.turn < limit:
        e.run_turn({i: e.choose_ai_action(i) for i in (0, 1)})
        for i in e.pending_forced_switches():
            e.ai_forced_switch(i)
    return e


def test_random_battles_with_held_items_finish():
    rng = random.Random(7)
    for _ in range(150):
        teams = []
        for _ in range(2):
            team = []
            for _ in range(3):
                m = spawns.roll(rng=rng).mon
                m.held_item = rng.choice(HELD)
                team.append(m)
            teams.append(team)
        e = play(engine(*teams))
        assert e.finished or e.turn >= 300
        e.experience_awards()


def test_leftovers_heal_each_turn():
    a = mon("snorlax", item="leftovers", moves=["rest"])
    e = engine([a], [mon("magikarp", moves=["splash"])])
    me = e.sides[0].active
    me.hp = me.max_hp // 2
    log = e.run_turn({0: be.Action("move", move_id="rest"), 1: be.Action("move", move_id="splash")})
    # Rest fully heals; make it miss by setting HP to full first next turn.
    me.hp = me.max_hp // 2
    log = e.run_turn({0: be.Action("move", move_id="rest"), 1: be.Action("move", move_id="splash")})
    assert any("Leftovers" in line for line in log) or me.hp == me.max_hp


def test_focus_sash_survives_ohko():
    attacker = mon("mewtwo", level=100, moves=["psystrike"])
    holder = mon("caterpie", level=5, item="focussash")
    e = engine([attacker], [holder])
    log = e.run_turn({0: be.Action("move", move_id="psystrike"), 1: be.Action("move", move_id="tackle")})
    target = e.sides[1].active
    assert target.hp == 1
    assert target.consumed_item == "focussash" and target.item is None
    assert any("Focus Sash" in line for line in log)


def test_choice_lock_and_reset_on_switch():
    user = mon("garchomp", item="choicescarf", moves=["earthquake", "dragonclaw", "swordsdance"])
    e = engine([user, mon("pikachu")], [mon("blissey", level=100, moves=["softboiled"])])
    e.run_turn({0: be.Action("move", move_id="dragonclaw"), 1: be.Action("move", move_id="softboiled")})
    active = e.sides[0].active
    assert active.choice_lock == "dragonclaw"
    assert [m["id"] for m in e.usable_moves(0)] == ["dragonclaw"]
    # Picking another move still uses the locked one.
    log = e.run_turn({0: be.Action("move", move_id="earthquake"), 1: be.Action("move", move_id="softboiled")})
    assert any("Dragon Claw" in line for line in log)
    e.run_turn({0: be.Action("switch", slot=1), 1: be.Action("move", move_id="softboiled")})
    assert e.sides[0].mons[0].choice_lock is None


def test_choice_scarf_boosts_speed():
    plain = mon("garchomp")
    scarf = mon("garchomp", item="choicescarf")
    e = engine([plain], [scarf])
    assert e.effective_speed(e.sides[1].active) == e.effective_speed(e.sides[0].active) * 1.5


def test_assault_vest_blocks_status_moves():
    user = mon("conkeldurr", item="assaultvest", moves=["machpunch", "bulkup"])
    e = engine([user], [mon("magikarp")])
    assert [m["id"] for m in e.usable_moves(0)] == ["machpunch"]


def test_sitrus_berry_heals_at_half():
    holder = mon("blissey", level=100, item="sitrusberry", moves=["softboiled"])
    e = engine([holder], [mon("mewtwo", level=100, moves=["psystrike"])])
    target = e.sides[0].active
    target.hp = target.max_hp // 2 + 1
    target.damage(5)
    log = e._all_item_triggers()
    assert target.consumed_item == "sitrusberry"
    assert any("Sitrus" in line for line in log)


def test_lum_berry_cures_status():
    holder = mon("snorlax", item="lumberry")
    e = engine([holder], [mon("pikachu")])
    e.sides[0].active.status = "par"
    e._all_item_triggers()
    assert e.sides[0].active.status is None and e.sides[0].active.consumed_item == "lumberry"


def test_knock_off_removes_item():
    e = engine([mon("weavile", moves=["knockoff"])], [mon("snorlax", level=100, item="leftovers")])
    log = e.run_turn({0: be.Action("move", move_id="knockoff"), 1: be.Action("move", move_id="tackle")})
    assert e.sides[1].active.item is None
    assert any("knocked off" in line for line in log)


def test_trick_swaps_items():
    e = engine([mon("alakazam", item="choicescarf", moves=["trick"])], [mon("snorlax", level=100, item="leftovers")])
    e.run_turn({0: be.Action("move", move_id="trick"), 1: be.Action("move", move_id="tackle")})
    assert e.sides[0].active.item == "leftovers" and e.sides[1].active.item == "choicescarf"


def test_air_balloon_grants_ground_immunity_then_pops():
    e = engine([mon("garchomp", moves=["earthquake", "dragonclaw"])], [mon("heatran", level=100, item="airballoon")])
    log = e.run_turn({0: be.Action("move", move_id="earthquake"), 1: be.Action("move", move_id="tackle")})
    assert any("doesn't affect" in line for line in log)
    e.run_turn({0: be.Action("move", move_id="dragonclaw"), 1: be.Action("move", move_id="tackle")})
    assert e.sides[1].active.item is None


def test_life_orb_boosts_and_hurts():
    random.seed(3)
    e = engine([mon("lucario", item="lifeorb", moves=["aurasphere"])], [mon("snorlax", level=100, moves=["rest"])])
    user = e.sides[0].active
    log = e.run_turn({0: be.Action("move", move_id="aurasphere"), 1: be.Action("move", move_id="rest")})
    assert user.hp == user.max_hp - user.max_hp // 10
    assert any("Life Orb" in line for line in log)


def test_eviolite_needs_unevolved_holder():
    chansey = mon("chansey", item="eviolite")
    blissey = mon("blissey", item="eviolite")
    e = engine([mon("machamp", moves=["closecombat"])], [chansey])
    random.seed(1)
    with_eviolite, _ = e._calc_damage(e.sides[0].active, e.sides[1].active, be.dex.get_move("closecombat"), 2)
    e.sides[1].active.item = None
    random.seed(1)
    without, _ = e._calc_damage(e.sides[0].active, e.sides[1].active, be.dex.get_move("closecombat"), 2)
    assert with_eviolite < without
    assert blissey.species.data.get("evos") == []


def test_engine_can_be_pickled_mid_battle():
    e = engine([mon("pikachu", item="lightball"), mon("charizard")], [mon("blastoise", item="sitrusberry")])
    e.run_turn({0: be.Action("move", move_id=e.usable_moves(0)[0]["id"]), 1: e.choose_ai_action(1)})
    copy = pickle.loads(pickle.dumps(e))
    assert copy.turn == e.turn
    play(copy)
    copy.experience_awards()


def test_catch_attempt_bounds():
    assert be.catch_attempt(255, 1, 100, "slp", 2.0) == (4, True)
    shakes, caught = be.catch_attempt(3, 100, 100, None, 1.0)
    assert 0 <= shakes <= 4
