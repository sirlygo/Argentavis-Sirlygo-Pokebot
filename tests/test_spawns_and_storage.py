"""Spawn rarity, biomes, time of day, and the database."""
import collections
import datetime
import json
import random

import db
import guild_config
import spawns
import users


def test_rarity_tiers():
    rng = random.Random(42)
    counts = collections.Counter(spawns.roll(rng=rng).tier for _ in range(20000))
    rare_share = (counts["legendary"] + counts["mythical"]) / 20000
    assert rare_share < 0.012
    assert counts["common"] > counts["uncommon"] > counts["rare"] > counts["pseudo"]
    assert spawns.tier_of(spawns.classes.Species.load_index("mewtwo").data) == "legendary"
    assert spawns.tier_of(spawns.classes.Species.load_index("mew").data) == "mythical"
    assert spawns.tier_of(spawns.classes.Species.load_index("dragonite").data) == "pseudo"
    assert spawns.tier_of(spawns.classes.Species.load_index("pidgey").data) == "common"


def test_biomes_and_night_shift_types():
    def share(biome, period, wanted):
        rng = random.Random(1)
        rolls = [spawns.roll(biome, period, rng) for _ in range(3000)]
        return sum(1 for r in rolls if set(r.mon.species.types) & wanted) / len(rolls)

    assert share("water", "", {"Water"}) > 2 * share("mixed", "", {"Water"})
    assert share("mixed", "night", {"Dark", "Ghost"}) > 1.5 * share("mixed", "day", {"Dark", "Ghost"})


def test_time_of_day_uses_server_timezone():
    noon_utc = datetime.datetime(2026, 6, 1, 12, tzinfo=datetime.timezone.utc)
    assert spawns.period_for_hour(spawns.local_hour("UTC", noon_utc)) == "day"
    assert spawns.period_for_hour(spawns.local_hour("Pacific/Auckland", noon_utc)) == "night"
    assert spawns.local_hour("Not/AZone", noon_utc) == 12
    guild_config.update(5, time_of_day=False)
    assert spawns.guild_period(5) == ""


def test_wild_held_items_appear_sometimes():
    rng = random.Random(3)
    items = [spawns.roll(rng=rng).mon.held_item for _ in range(2000)]
    held = [i for i in items if i]
    assert 0.03 < len(held) / len(items) < 0.15


def test_legacy_json_profiles_are_imported(tmp_path):
    legacy = tmp_path / "users"
    legacy.mkdir()
    (legacy / "123.json").write_text(json.dumps({"uid": 123, "name": "Old", "bp": 42, "items": {}, "pokemon": []}))
    old_dir = db.LEGACY_USER_DIR
    db.LEGACY_USER_DIR = str(legacy)
    try:
        db.reset_connection(str(tmp_path / "migrated.db"))
        assert 123 in db.USERS and db.USERS[123]["bp"] == 42
        db.USERS[123]["bp"] = 50
        db.USERS.save_item(123)
        db.reset_connection(str(tmp_path / "migrated.db"))  # imported only once
        assert db.USERS[123]["bp"] == 50
    finally:
        db.LEGACY_USER_DIR = old_dir


def test_legacy_guild_settings_are_imported(tmp_path, monkeypatch):
    folder = tmp_path / "guilds"
    folder.mkdir()
    (folder / "42.json").write_text(json.dumps({"spawn_rate": "rare", "battle_channel": 9}))
    monkeypatch.setattr(guild_config, "LEGACY_GUILD_DIR", str(folder))
    guild_config.clear_cache()
    assert guild_config.get(42)["spawn_rate"] == "rare"
    guild_config.clear_cache()
    (folder / "42.json").unlink()
    assert guild_config.get(42)["battle_channel"] == 9  # now stored in the database


def test_scopes_and_leaderboard_listing():
    class Member:
        def __init__(self, uid, name):
            self.id, self.display_name, self.name = uid, name, name

    users.register(Member(1, "A"))
    with db.scoped("555"):
        users.register(Member(2, "B"))
        assert [uid for uid, _ in db.USERS.all_items()] == [2]
        assert 1 not in db.USERS
    assert [uid for uid, _ in db.USERS.all_items()] == [1]
    db.USERS.clear_cache()
    assert db.USERS[1]["name"] == "A"  # survives a cache flush
