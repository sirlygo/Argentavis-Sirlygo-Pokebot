"""Daily rewards, quests, gyms, the Elite Four and ranked battles."""
import datetime
import random

import battle
import classes
import db
import gyms
import quests
import ranked
import users
from conftest import arun
from fakes import FakeMember, button

UTC = datetime.timezone.utc


def give(uid, name, level=50, **kw):
    users.catch_pokemon(uid, classes.Individual(classes.Species.load_index(name), level=level, **kw), "ultraball")


def day(n, hour=12):
    return datetime.datetime(2026, 12, 1, hour, tzinfo=UTC) + datetime.timedelta(days=n)


# ---------------------------------------------------------------- daily / quests

def test_daily_streak(ash):
    users.register(ash)
    ok, _ = quests.claim_daily(ash.id, day(0))
    assert ok and db.USERS[ash.id]["daily"]["streak"] == 1
    ok, _ = quests.claim_daily(ash.id, day(0, 23))
    assert not ok  # once per day
    for n in range(1, 7):
        assert quests.claim_daily(ash.id, day(n))[0]
    assert db.USERS[ash.id]["daily"]["streak"] == 7
    assert db.USERS[ash.id]["items"].get("ultraball", 0) >= 3  # day 7 bonus
    quests.claim_daily(ash.id, day(9))  # missed a day
    assert db.USERS[ash.id]["daily"]["streak"] == 1
    assert db.USERS[ash.id]["daily"]["best"] == 7


def test_quests_track_and_claim(ash):
    users.register(ash)
    state = quests.ensure(ash.id)
    assert len(state["daily"]) == quests.DAILY_COUNT and len(state["weekly"]) == quests.WEEKLY_COUNT
    assert quests.ensure(ash.id)["daily"] == state["daily"]  # stable within a day
    # Force known quests so the test doesn't depend on the random pick.
    state["daily"] = [quests._make_quest("catch", False, random.Random(1)),
                      quests._make_quest("catch_type", False, random.Random(2)),
                      quests._make_quest("chat", False, random.Random(3))]
    state["daily"][1]["type"] = "Electric"
    db.USERS.save_item(ash.id)
    catch_goal = state["daily"][0]["n"]
    for _ in range(catch_goal):
        give(ash.id, "pikachu")
    assert state["daily"][0]["progress"] == catch_goal
    assert state["daily"][1]["progress"] == min(state["daily"][1]["n"], catch_goal)
    before = db.USERS[ash.id]["bp"]
    bp, items, names = quests.claim(ash.id)
    assert names and bp > 0 and db.USERS[ash.id]["bp"] == before + bp
    assert quests.claim(ash.id)[2] == []  # can't claim twice


def test_quests_command_and_claim_button(bot, ash):
    async def go():
        await bot.run(ash, "profile")
        msg = (await bot.run(ash, "quests")).sent[0]
        state = quests.ensure(ash.id)
        state["daily"][0]["progress"] = state["daily"][0]["n"]
        db.USERS.save_item(ash.id)
        i = await bot.click(button(msg.view, "Claim"), FakeMember(333, "Misty"), msg)
        assert "aren't your quests" in i.text()
        await bot.click(button(msg.view, "Claim"), ash, msg)
        assert "Claimed 1 quest" in msg.embed.description
    arun(go())


# ---------------------------------------------------------------------- gyms

def test_all_leader_teams_are_valid():
    for leader in gyms.GYMS + gyms.LEAGUE:
        team = gyms.build_team(leader)
        assert len(team) == len(leader.team), leader.name
        for mon in team:
            assert 1 <= len(mon.moves) <= 4
            assert any(m["category"] != "Status" for m in mon.get_move_objects()), (leader.name, mon.species.name)
    levels = [g.level_cap for g in gyms.GYMS]
    assert levels == sorted(levels)


def _win(session):
    for mon in session.engine.sides[1].mons:
        mon.hp = 0
    session.engine.finished = True
    session.engine.winner = 0


def test_gym_progression_and_league(bot, ash):
    async def go():
        await bot.run(ash, "profile")
        give(ash.id, "mewtwo", 100)
        i = await bot.run(ash, "gym challenge", leader=None)
        session = battle.USER_SESSIONS[ash.id]
        assert session.mode == "gym" and session.meta["leader"] == "marisol"
        await battle.forfeit(ash.id)
        assert gyms.badges(ash.id) == []

        i = await bot.run(ash, "gym challenge", leader=type("C", (), {"value": "seren"})())
        assert "in order" in i.text()

        for gym in gyms.GYMS:
            await bot.run(ash, "gym challenge")
            session = battle.USER_SESSIONS[ash.id]
            assert session.meta["leader"] == gym.key
            _win(session)
            await session._conclude()
            assert gym.key in gyms.badges(ash.id)
            assert any(gym.badge in note for note in session.result.notes)
        assert db.USERS[ash.id]["items"].get("dragonfang") == 1

        # Rematch pays less and gives no new badge
        bp = db.USERS[ash.id]["bp"]
        await bot.run(ash, "gym challenge", leader=type("C", (), {"value": "marisol"})())
        session = battle.USER_SESSIONS[ash.id]
        _win(session)
        await session._conclude()
        assert db.USERS[ash.id]["bp"] - bp == int(gyms.GYMS[0].bp * gyms.REMATCH_SHARE)

        # League: beat two, lose, start over; then win them all
        for _ in range(2):
            await bot.run(ash, "gym challenge")
            session = battle.USER_SESSIONS[ash.id]
            assert session.mode == "elite4"
            _win(session)
            await session._conclude()
        assert gyms.league_state(ash.id)["e4"] == 2
        await bot.run(ash, "gym challenge")
        await battle.forfeit(ash.id)
        assert gyms.league_state(ash.id)["e4"] == 0
        for member in gyms.LEAGUE:
            await bot.run(ash, "gym challenge", leader=type("C", (), {"value": "league"})())
            session = battle.USER_SESSIONS[ash.id]
            assert session.meta["leader"] == member.key
            _win(session)
            await session._conclude()
        state = gyms.league_state(ash.id)
        assert state["champion"] == 1 and state["hall_of_fame"]
        profile = (await bot.run(ash, "profile")).text()
        assert "Champion ×1" in profile and "Hall of Fame" in profile
        assert (await bot.run(ash, "gym list")).sent
    arun(go())


def test_real_gym_battle_through_buttons(bot, ash):
    random.seed(2)

    async def go():
        await bot.run(ash, "profile")
        give(ash.id, "mewtwo", 100, held_item="leftovers")
        await bot.run(ash, "gym challenge")
        session = battle.USER_SESSIONS[ash.id]
        message = session.message
        for _ in range(100):
            if session.finished:
                break
            i = await bot.click(button(message.view, "Fight"), ash, message)
            options = [b for b in i.sent[-1].view.children if not b.disabled]
            await bot.click(options[0], ash, i.sent[-1])
        assert session.finished and session.engine.winner == 0
        assert "marisol" in gyms.badges(ash.id)
    arun(go())


def test_consumed_berries_are_gone_after_wild_and_gym_battles(bot, ash):
    async def go():
        await bot.run(ash, "profile")
        give(ash.id, "blissey", 100, held_item="sitrusberry")
        await bot.run(ash, "gym challenge")
        session = battle.USER_SESSIONS[ash.id]
        mon = session.engine.sides[0].active
        mon.hp = mon.max_hp // 3
        session.engine._all_item_triggers()
        _win(session)
        await session._conclude()
        assert db.USERS[ash.id]["pokemon"][0]["item"] == ""
    arun(go())


# -------------------------------------------------------------------- ranked

def test_elo_math():
    a, b = ranked.new_ratings(1000, 1000, 1)
    assert a == 1016 and b == 984
    a, b = ranked.new_ratings(1400, 1000, 1)
    assert a - 1400 < 5  # beating a much weaker player barely moves you
    assert ranked.tier(1550)[0] == "Master" and ranked.tier(900)[0] == "Poké"


def test_ranked_battle_updates_ratings_and_pair_limit(bot, ash, gary):
    async def go():
        for u in (ash, gary):
            await bot.run(u, "profile")
            give(u.id, "garchomp", 90)
        for game in range(ranked.RANKED_PAIR_LIMIT + 1):
            chal = (await bot.run(ash, "battle", opponent=gary, ranked_battle=True)).sent[0]
            assert "ranked" in chal.content
            await bot.click(button(chal.view, "Accept"), gary, chal)
            session = battle.USER_SESSIONS[ash.id]
            assert session.mode == "ranked" and session.level == 50
            i = await bot.click(button(session.message.view, "Bag"), ash, session.message)
            assert "aren't allowed" in i.text()
            await battle.forfeit(gary.id)
        a, b = ranked.stats(ash.id), ranked.stats(gary.id)
        assert a["wins"] == ranked.RANKED_PAIR_LIMIT + 1
        assert a["rating"] > 1000 > b["rating"]
        assert any("No rating change" in n for n in session.result.notes)
        board = (await bot.run(ash, "leaderboard", board=type("C", (), {"value": "ranked"})())).text()
        assert "Ash" in board and "Gary" in board
    arun(go())
