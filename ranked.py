"""
Ranked battles: /battle opponent:@someone ranked:True.

Every Pokémon is set to Lv50 so trained-up teams can't just steamroll, bag
items are off, and both players' ratings change with the standard Elo
formula (everyone starts at 1000). To stop two friends farming rating, only
the first RANKED_PAIR_LIMIT games between the same pair in 24 hours count.
"""
from __future__ import annotations

import time
from typing import List, Tuple

import battle
import users
from db import USERS

START_RATING = 1000
K_FACTOR = 32
NEW_PLAYER_K = 48       # faster movement for a player's first games
NEW_PLAYER_GAMES = 10
RANKED_LEVEL = 50
RANKED_PAIR_LIMIT = 3
PAIR_WINDOW = 24 * 3600

TIERS = (
    (1500, "Master", "🟣"),
    (1300, "Ultra", "🟡"),
    (1100, "Great", "🔵"),
    (0, "Poké", "🔴"),
)


def stats(uid: int) -> dict:
    user = users.ensure_user_record(uid)
    data = user.setdefault("ranked", {})
    data.setdefault("rating", START_RATING)
    data.setdefault("peak", START_RATING)
    data.setdefault("wins", 0)
    data.setdefault("losses", 0)
    data.setdefault("draws", 0)
    data.setdefault("recent", [])  # [[opponent id, timestamp], ...]
    return data


def games(data: dict) -> int:
    return data.get("wins", 0) + data.get("losses", 0) + data.get("draws", 0)


def tier(rating: int) -> Tuple[str, str]:
    for floor, name, emoji in TIERS:
        if rating >= floor:
            return name, emoji
    return TIERS[-1][1], TIERS[-1][2]


def tier_text(rating: int) -> str:
    name, emoji = tier(rating)
    return f"{emoji} {name} Ball tier · {rating}"


def expected(rating_a: float, rating_b: float) -> float:
    return 1 / (1 + 10 ** ((rating_b - rating_a) / 400))


def new_ratings(rating_a: int, rating_b: int, score_a: float, k_a: int = K_FACTOR, k_b: int = K_FACTOR) -> Tuple[int, int]:
    exp_a = expected(rating_a, rating_b)
    a = round(rating_a + k_a * (score_a - exp_a))
    b = round(rating_b + k_b * ((1 - score_a) - (1 - exp_a)))
    return a, b


def recent_games(uid: int, opponent: int, now: float) -> int:
    return sum(1 for opp, ts in stats(uid)["recent"] if opp == opponent and now - ts < PAIR_WINDOW)


def record(a_id: int, b_id: int, score_a: float, now: float = None) -> List[str]:
    """Apply a ranked result. score_a: 1 = a won, 0 = b won, 0.5 = draw."""
    now = now or time.time()
    a, b = stats(a_id), stats(b_id)
    counted = recent_games(a_id, b_id, now) < RANKED_PAIR_LIMIT
    for data, opp in ((a, b_id), (b, a_id)):
        data["recent"] = [r for r in data["recent"] if now - r[1] < PAIR_WINDOW] + [[opp, now]]
    if score_a == 1:
        a["wins"] += 1
        b["losses"] += 1
    elif score_a == 0:
        a["losses"] += 1
        b["wins"] += 1
    else:
        a["draws"] += 1
        b["draws"] += 1
    if not counted:
        USERS.save_item(a_id)
        USERS.save_item(b_id)
        return [f"⚖️ No rating change: you've already played {RANKED_PAIR_LIMIT} ranked games against each other today."]
    k_a = NEW_PLAYER_K if games(a) <= NEW_PLAYER_GAMES else K_FACTOR
    k_b = NEW_PLAYER_K if games(b) <= NEW_PLAYER_GAMES else K_FACTOR
    old_a, old_b = a["rating"], b["rating"]
    a["rating"], b["rating"] = new_ratings(old_a, old_b, score_a, k_a, k_b)
    for data in (a, b):
        data["peak"] = max(data["peak"], data["rating"])
    USERS.save_item(a_id)
    USERS.save_item(b_id)
    lines = []
    for uid, old, new in ((a_id, old_a, a["rating"]), (b_id, old_b, b["rating"])):
        name = users.get_display_name(uid)
        change = new - old
        promo = ""
        if tier(new)[0] != tier(old)[0]:
            promo = f" → {'promoted' if new > old else 'dropped'} to {tier(new)[1]} {tier(new)[0]}!"
        lines.append(f"📈 {name}: {old} → **{new}** ({change:+d}){promo}")
    return lines


def on_battle_end(session: "battle.BattleSession") -> List[str]:
    a, b = session.participants
    if a.user_id is None or b.user_id is None:
        return []
    winner = session.engine.winner
    score = 0.5 if winner is None else (1.0 if winner == 0 else 0.0)
    return record(a.user_id, b.user_id, score)


battle.FINISH_HOOKS["ranked"] = on_battle_end
