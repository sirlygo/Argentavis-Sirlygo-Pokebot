import datetime
from typing import TYPE_CHECKING, Iterable, List, Optional, Sequence

import discord

import classes
import dex
from db import ITEMS, USERS
import economy
import quests

if TYPE_CHECKING:
    from battle import BattleParticipant, BattleResult

"""
This module defines all the embeds that the bot can display.

An embed is a panel with information arranged hierarchically.
"""

STAT_ORDER = classes.STAT_KEYS
STAT_LABELS = {
    "hp": "HP",
    "attack": "Attack",
    "defense": "Defense",
    "sp_attack": "Sp. Atk",
    "sp_defense": "Sp. Def",
    "speed": "Speed",
}
SHORT_LABELS = {"hp": "HP ", "atk": "Atk", "def": "Def", "spa": "SpA", "spd": "SpD", "spe": "Spe"}
BALL_EMOJI = {
    "pokeball": "<:poke:1092956340349046844>",
    "greatball": "<:great:1092956339166248961>",
    "ultraball": "<:ultra:1092956341670252624>",
}
TYPE_COLORS = {
    "Normal": 0xA8A77A, "Fire": 0xEE8130, "Water": 0x6390F0, "Electric": 0xF7D02C, "Grass": 0x7AC74C,
    "Ice": 0x96D9D6, "Fighting": 0xC22E28, "Poison": 0xA33EA1, "Ground": 0xE2BF65, "Flying": 0xA98FF3,
    "Psychic": 0xF95587, "Bug": 0xA6B91A, "Rock": 0xB6A136, "Ghost": 0x735797, "Dragon": 0x6F35FC,
    "Dark": 0x705746, "Steel": 0xB7B7CE, "Fairy": 0xD685AD,
}


def _type_color(types) -> int:
    return TYPE_COLORS.get(types[0], 0xE12005) if types else 0xE12005


def _trim(text: str, limit: int = 1024) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


############################
# Help Embeds
############################

def help():
    desc = "Wild Pokémon appear every so often. Catch them, fill your Pokédex, and battle other trainers! Chatting earns BP."
    em = discord.Embed(title="Mew Pokébot", description=desc, color=0xA0A1B0)
    em.set_thumbnail(url="https://i.pinimg.com/originals/05/51/f5/0551f506725ac1deeaa85d46f8b9a5fd.jpg")
    em.add_field(
        name="📖 Pokédex",
        value=(
            "`/dex` your progress · `/dex pokemon:` an entry (unlocks fully once caught; try `shiny: True`)\n"
            "`/dexmissing` what you still need · `/move` · `/ability` · `/type`"
        ),
        inline=False,
    )
    em.add_field(
        name="🎒 Your Pokémon",
        value=(
            "`/starter` pick your first partner · `/profile` · `/summary` · `/box` (browse and swap) · `/party view|add|remove|swap|auto`\n"
            "`/moves` · `/learn` · `/evolve` · `/nickname` · `/release` · `/train`\n"
            "`/hold` give a held item or berry · `/takeitem`"
        ),
        inline=False,
    )
    em.add_field(
        name="⚔️ Battling",
        value=(
            "`/battle opponent:@trainer` (optional `level:`, or `ranked: True` for a rated Lv50 battle).\n"
            "Use the **Fight / Pokémon / Bag** buttons: your menu is private. `/forfeit` to give up.\n"
            "Wild Pokémon: press **Battle** to weaken it, then throw balls from the **Bag**.\n"
            "`/gym list` · `/gym challenge`: earn 8 badges, then take on the Elite Four.\n"
            "Once per battle: **Mega Evolve** (hold the Mega Stone), use a **Z-Move** (hold a Z-Crystal) "
            "or **Terastallize** (`/teratype` changes it). Turn them on in the move menu."
        ),
        inline=False,
    )
    em.add_field(name="🔁 Trading", value="`/trade partner:@trainer`, set offers, both press **Confirm**. "
                                         "Some Pokémon evolve when traded!\n"
                                         "`/auction sell` · `/auction list`: bid on Pokémon and items", inline=False)
    em.add_field(name="🎯 Daily", value="`/daily` reward (keep your streak!) · `/quests` daily & weekly quests",
                 inline=False)
    em.add_field(name="🛒 Shop", value="`/shop` · `/buy` · `/bag`", inline=False)
    em.add_field(name="🏆 More", value="`/leaderboard` · `/roll` · `/egg` · `/dev`", inline=False)
    em.add_field(name="🛠️ Admins", value="`/setup` server dashboard · `/admin spawn` · `/invite` add Mew to another server",
                 inline=False)
    return em


def plug():
    title = "About the developer"
    desc = "Hi! I'm the one who wrote this bot. I go by Argentavis or Rad_butte, but you can also just call me butte.(he/it/she)"
    desc += "\n I've been writing discord bots since 2021, primarily for gaming, esports, LGBTQ, and streamer communities."
    desc += "\n I primarily write discord bots in discord.py, but i also know Unity and Godot gamedev, and am also learning rust."
    desc += "\n\n I'm an artist at heart: I see coding as a form of art: because any good artist is a problem-solver, \"How can i accomplish *this* as best as possible, or with as little as neccesary?\""
    desc += "\n I also do 2d and 3d art, and am writing short science fiction."
    desc += "\n Hit me up! Rad_Attraction_Towards_Pupper#6806"

    em = discord.Embed(title=title, description=desc, color=0xdd0c7f)
    em.set_thumbnail(url="https://img.booru.org/vb//images/6/6163a7412542541f42c5d37823b8ae5815977715.png")
    em.set_author(name="Argentavis/Rad_butte", url="https://buttegay.carrd.co/", icon_url="https://cdn.discordapp.com/attachments/1042247535911239702/1094139001344114688/dog_kek.png")
    em.set_image(url="https://cdn.discordapp.com/attachments/1042247535911239702/1094142289900740679/orcinus.PNG")

    em.add_field(name="Want your own custom discord bot?", value="Order my gig on Fiverr!\nhttps://www.fiverr.com/share/ymERYA")
    em.add_field(name="Interested in an art commission, 2d or 3d?", value="Hit me up and tell me more!")
    em.add_field(name="Want to learn how to code?", value="I can teach you how to make your own bot!\nhttps://www.fiverr.com/share/Xj7bPP")
    em.add_field(name="Check out Mew's source code!", value="https://github.com/Rad-Attraction/Argentavis-Sirlygo-Pokebot", inline=False)

    return em

############################
# Profile Embeds
############################

def _battle_value(entry) -> float:
    if isinstance(entry, dict):
        outcome = entry.get("outcome")
        if outcome == "win":
            return 1.0
        if outcome == "draw":
            return 0.5
        return 0.0
    if isinstance(entry, (list, tuple)) and entry:
        try:
            return float(entry[0])
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def _real_battles(user):
    return [b for b in user.get("battles", []) if not (isinstance(b, dict) and b.get("outcome") == "catch")]


def user_wincount(user):
    total = 0
    for battle in user.get("battles", []):
        if isinstance(battle, dict):
            if battle.get("outcome") == "win":
                total += 1
        elif isinstance(battle, (list, tuple)) and battle:
            if battle[0] == 1:
                total += 1
    return total


def user_winlossratio(user):
    battles = _real_battles(user)
    if not battles:
        return 0
    return sum(_battle_value(b) for b in battles) / len(battles)


def profile(user):
    udic = USERS[user.id]
    bp = udic.get("bp", 0)
    wins = user_wincount(udic)
    wlr = user_winlossratio(udic)
    seen = len(udic.get("dex_seen", []))
    caught = len(udic.get("dex_caught", []))
    desc = f":coin: {bp} BP\n:trophy: {wins} wins\n:lifter: {wlr:.2f} win rate\n📖 Pokédex: {caught} caught · {seen} seen / {dex.MAX_DEX}"
    league = udic.get("league", {})
    badge_keys = set(league.get("badges", []))
    if badge_keys or league.get("champion"):
        import gyms  # local import: gyms imports battle, which imports this module
        desc += f"\n🏅 Badges: {gyms.badge_line(user.id)} ({len(badge_keys)}/8)"
        if league.get("champion"):
            desc += f"\n👑 Champion ×{league['champion']}"
    ranked = udic.get("ranked")
    if ranked and (ranked.get("wins", 0) + ranked.get("losses", 0) + ranked.get("draws", 0)):
        import ranked as ranked_mod
        desc += (f"\n📈 Ranked: {ranked_mod.tier_text(ranked['rating'])} "
                 f"({ranked['wins']}W {ranked['losses']}L · peak {ranked['peak']})")
    streak = udic.get("daily", {}).get("streak", 0)
    if streak:
        desc += f"\n🔥 Daily streak: {streak}"
    title = getattr(user, "display_name", None) or getattr(user, "name", "Trainer")
    em = discord.Embed(title=title, description=desc, color=0xA0A1B0)
    if getattr(user, "display_avatar", None):
        em.set_thumbnail(url=user.display_avatar.url)

    roster_map = {}
    collection = []
    shinies = 0
    for index, mon_data in enumerate(udic.get("pokemon", []), start=1):
        mon = classes.Individual.from_dict(mon_data)
        if not mon:
            continue
        roster_map[mon_data.get("uid")] = mon
        shinies += mon.shiny
        if len(collection) < 10:
            collection.append(f"{index}. {mon.display()}")

    party_lines = []
    for idx, mon_id in enumerate(udic.get("party", []), start=1):
        mon = roster_map.get(mon_id)
        if mon:
            party_lines.append(f"{idx}. {mon.display()}")
    party_text = "\n".join(party_lines) if party_lines else "Set your party with `/party add`."
    em.add_field(name="Party", value=party_text, inline=False)

    pkcount = len(roster_map)
    collection_text = "\n".join(collection) if collection else "None yet."
    if pkcount > 10:
        collection_text += f"\n…and {pkcount - 10} more (`/box`)"
    em.add_field(name=f"Caught Pokémon: {pkcount}" + (f" (✨ {shinies})" if shinies else ""), value=collection_text, inline=False)

    balls = " · ".join(f"{BALL_EMOJI.get(k, '')} {economy.user_item_count(user.id, k)}" for k in ("pokeball", "greatball", "ultraball"))
    em.add_field(name="Poké Balls", value=balls + "\nSee everything with `/bag`.", inline=False)
    hall = league.get("hall_of_fame", [])
    if hall:
        entry = hall[-1]
        when = datetime.datetime.fromtimestamp(entry["date"]).strftime("%Y-%m-%d")
        em.add_field(name=f"🏛️ Hall of Fame ({when})", value=_trim(" · ".join(entry["team"])), inline=False)
    if user.id in USERS:
        ready = quests.claimable(user.id)
        if ready:
            em.set_footer(text=f"🎁 {ready} quest reward(s) ready: use /quests")
    return em


def bag(user):
    udic = USERS[user.id]
    items = {k: v for k, v in udic.get("items", {}).items() if v > 0 and k in ITEMS}
    title = getattr(user, "display_name", None) or getattr(user, "name", "Trainer")
    em = discord.Embed(title=f"{title}'s Bag", color=0xC08A3E, description=f":coin: {udic.get('bp', 0)} BP")
    if not items:
        em.add_field(name="Empty", value="Buy something with `/shop`!")
        return em
    by_cat = {}
    for key, qty in items.items():
        cat = ITEMS[key].get("category", "evolution")
        by_cat.setdefault(cat, []).append(f"{BALL_EMOJI.get(key, '•')} {ITEMS[key]['name']} ×{qty}")
    names = economy.CATEGORY_NAMES
    for cat, lines in sorted(by_cat.items(), key=lambda e: economy.CATEGORY_ORDER.index(e[0])
                             if e[0] in economy.CATEGORY_ORDER else 9):
        em.add_field(name=names.get(cat, cat.title()), value="\n".join(sorted(lines)), inline=False)
    return em


def party(user, party_members: Sequence[classes.Individual], roster_members: Sequence[classes.Individual], note: str = ""):
    title = getattr(user, "display_name", None) or getattr(user, "name", "Trainer")
    description = note or "Use `/party add` to add Pokémon from your collection."
    em = discord.Embed(title=f"{title}'s Party", description=description, color=0x5B6EE1)

    if getattr(user, "display_avatar", None):
        em.set_thumbnail(url=user.display_avatar.url)

    if party_members:
        lines = []
        for idx, mon in enumerate(party_members, start=1):
            item = f" @ {ITEMS[mon.held_item]['name']}" if mon.held_item and mon.held_item in ITEMS else ""
            lines.append(f"{idx}. {mon.display()}{item} — {dex.type_badge(mon.types)}")
        em.add_field(name="Active Party", value="\n".join(lines), inline=False)
    else:
        em.add_field(name="Active Party", value="No Pokémon selected. Try `/party add`.", inline=False)

    if roster_members:
        lines = []
        for idx, mon in enumerate(roster_members, start=1):
            lines.append(f"{idx}. {mon.display()}")
            if idx == 20:
                lines.append(f"… see `/box` for all {len(roster_members)}")
                break
        em.add_field(name="Collection", value="\n".join(lines), inline=False)
    else:
        em.add_field(name="Collection", value="You haven't caught any Pokémon yet.", inline=False)

    return em


def box(user, roster: Sequence[classes.Individual], page: int = 1, per_page: int = 20):
    title = getattr(user, "display_name", None) or getattr(user, "name", "Trainer")
    pages = max(1, (len(roster) + per_page - 1) // per_page)
    page = max(1, min(pages, page))
    em = discord.Embed(title=f"{title}'s PC Box", color=0x5B6EE1)
    start = (page - 1) * per_page
    lines = []
    for idx, mon in enumerate(roster[start:start + per_page], start=start + 1):
        lines.append(f"`{idx:>3}` {mon.display()} · {mon.nature} · IVs {mon.iv_percent():.0f}%")
    em.description = "\n".join(lines) if lines else "No Pokémon yet. Catch some wild ones!"
    em.set_footer(text=f"Page {page}/{pages} · {len(roster)} Pokémon · `/box page:` · `/summary`")
    return em


############################
# Pokemon Embeds
############################

def _bar(value: int, maximum: int = 255, width: int = 12) -> str:
    filled = max(1, round(value / maximum * width))
    return "█" * min(width, filled) + "░" * max(0, width - filled)


def stat_blocks(pokemon):
    """Kept for compatibility: a text block of base stats (Species) or stats (Individual)."""
    if isinstance(pokemon, classes.Individual):
        stats = pokemon.get_stats()
        values = [(STAT_LABELS[k], stats[k]) for k in STAT_ORDER]
        maximum = max(400, max(stats.values()))
    else:
        values = [(SHORT_LABELS[k], pokemon.base_stats[k]) for k in dex.STAT_ORDER]
        maximum = 255
    return "\n".join(f"{name:<7} {_bar(v, maximum)} {v}" for name, v in values)


HIDDEN_NAME = "?????"


def dex_state(viewer_id: Optional[int], number: int) -> str:
    """How far a trainer has got with a species: "caught", "seen" (came across it) or "unseen".

    Unseen Pokémon stay hidden in the Pokédex, seen ones show only their name, picture and
    types, and the full entry (stats, abilities, flavour text...) unlocks once caught.
    """
    if viewer_id is not None and viewer_id in USERS:
        user = USERS[viewer_id]
        if number in user.get("dex_caught", []):
            return "caught"
        if number in user.get("dex_seen", []):
            return "seen"
    return "unseen"


def _evolution_tree(species: classes.Species, viewer_id: Optional[int] = None) -> str:
    root = species
    seen = set()
    while root.prevo() and root.id not in seen:
        seen.add(root.id)
        root = root.prevo()

    lines: List[str] = []

    def walk(node: classes.Species, depth: int) -> None:
        known = viewer_id is None or dex_state(viewer_id, node.pokedex_number) != "unseen"
        name = node.name if known else HIDDEN_NAME
        name = f"**{name}**" if node == species else name
        if depth == 0:
            lines.append(name)
        else:
            lines.append(f"{'　' * (depth - 1)}↳ {name} — *{node.evolution_method()}*")
        for child in node.evolutions():
            walk(child, depth + 1)

    walk(root, 0)
    if len(lines) == 1:
        return "Does not evolve."
    return _trim("\n".join(lines))


def _matchup_text(types) -> str:
    groups = dex.defensive_matchups(types)
    rows = []
    for mult, label in ((4, "4× weak"), (2, "2× weak"), (0.5, "½ resist"), (0.25, "¼ resist"), (0, "Immune")):
        if groups.get(mult):
            rows.append(f"**{label}:** " + " ".join(f"{dex.TYPE_EMOJI.get(t, '')}{t}" for t in sorted(groups[mult])))
    return "\n".join(rows) or "No notable matchups."


def _gender_text(data: dict) -> str:
    if data.get("gender") == "N":
        return "Genderless"
    if data.get("gender") == "M":
        return "♂ 100%"
    if data.get("gender") == "F":
        return "♀ 100%"
    ratio = data.get("genderRatio") or {"M": 0.5, "F": 0.5}
    return f"♂ {ratio.get('M', 0.5) * 100:g}% · ♀ {ratio.get('F', 0.5) * 100:g}%"


def pokedex(pokemon_id, shiny: bool = False, viewer_id: Optional[int] = None):
    """A full Pokédex entry. Accepts a dex number, name, or Species."""
    species = pokemon_id if isinstance(pokemon_id, classes.Species) else classes.Species.load_index(pokemon_id)
    if species is None:
        return discord.Embed(title="Pokémon not found", description="Try `/dex pokemon: pikachu`.", color=0xE12005)
    state = dex_state(viewer_id, species.pokedex_number) if viewer_id is not None else "caught"
    if state == "unseen":
        em = discord.Embed(title=f"#{species.pokedex_number:04d} {HIDDEN_NAME}", color=0x555555,
                           description="You haven't come across this Pokémon yet.\n"
                                       "Battle or try to catch wild Pokémon to fill in your Pokédex!")
        em.set_footer(text=f"National Dex #{species.pokedex_number} · ❔ Not yet seen")
        return em
    if state == "seen":
        em = discord.Embed(title=f"#{species.pokedex_number:04d} {species.name}" + (" ✨" if shiny else ""),
                           color=_type_color(species.types),
                           description=dex.type_badge(species.types) + "\n\n🔒 Catch it to unlock its Pokédex "
                                       "entry: stats, abilities, evolutions and more.")
        em.set_thumbnail(url=species.battle_sprite(shiny))
        em.set_footer(text=f"National Dex #{species.pokedex_number} · 👁 Seen, not caught")
        return em
    d = species.data
    title = f"#{species.pokedex_number:04d} {species.name}" + (" ✨" if shiny else "")
    desc_lines = [f"*The {species.genus}*" if species.genus else ""]
    desc_lines.append(dex.type_badge(species.types))
    if species.status != "Normal":
        desc_lines.append(f"🌟 {species.status} Pokémon")
    if species.flavor:
        desc_lines.append(f"\n> {species.flavor}")
    em = discord.Embed(title=title, description="\n".join(x for x in desc_lines if x is not None), color=_type_color(species.types))

    stats = "\n".join(f"{SHORT_LABELS[k]} {_bar(species.base_stats[k])} {species.base_stats[k]}" for k in dex.STAT_ORDER)
    em.add_field(name=f"Base Stats (BST {species.get_bst()})", value=f"```{stats}```", inline=False)
    abilities = []
    for slot in ("0", "1", "H", "S"):
        name = d.get("abilities", {}).get(slot)
        if not name:
            continue
        info = dex.get_ability(name)
        short = f" — {info['shortDesc']}" if info and info.get("shortDesc") else ""
        hidden = " *(Hidden)*" if slot == "H" else ""
        abilities.append(f"**{name}**{hidden}{short}")
    em.add_field(name="Abilities", value=_trim("\n".join(abilities) or "—"), inline=False)
    em.add_field(name="Height / Weight", value=f"{d.get('heightm', '?')} m / {d.get('weightkg', '?')} kg")
    em.add_field(name="Gender", value=_gender_text(d))
    em.add_field(name="Catch Rate", value=f"{species.catch_rate} ({species.catch_rate / 255 * 100:.1f}% w/ Poké Ball at full HP)")
    em.add_field(name="Growth Rate", value=species.growth_rate.replace("-", " ").title())
    ev = d.get("ev_yield") or {}
    em.add_field(name="EV Yield", value=", ".join(f"{v} {dex.STAT_NAMES[k]}" for k, v in ev.items()) or "—")
    em.add_field(name="Egg Groups", value=", ".join(d.get("eggGroups", [])) or "—")
    em.add_field(name="Base Exp / Friendship", value=f"{species.base_experience} / {species.base_friendship}")
    tier = d.get("tier") or "—"
    nat = d.get("natDexTier")
    em.add_field(name="Showdown Tier", value=f"{tier}" + (f" · NatDex {nat}" if nat and nat != tier else ""))
    em.add_field(name="Generation", value=f"Gen {species.generation}")
    em.add_field(name="Evolution", value=_evolution_tree(species, viewer_id), inline=False)
    em.add_field(name="Type Defenses", value=_matchup_text(species.types), inline=False)
    formes = [f for f in d.get("otherFormes", []) if "Gmax" not in f and "Totem" not in f]
    if d.get("baseSpecies") and d["baseSpecies"] != species.name:
        formes = [d["baseSpecies"]] + formes
    if formes:
        em.add_field(name="Other Forms", value=_trim(", ".join(formes)), inline=False)
    em.set_image(url=species.naive_image(shiny))
    em.set_thumbnail(url=species.battle_sprite(shiny))

    footer = f"National Dex #{species.pokedex_number}"
    if viewer_id is not None and viewer_id in USERS:
        u = USERS[viewer_id]
        if species.pokedex_number in u.get("dex_caught", []):
            footer += " · ✅ You've caught this Pokémon"
        elif species.pokedex_number in u.get("dex_seen", []):
            footer += " · 👁 Seen, not caught"
        else:
            footer += " · ❔ Not yet seen"
    footer += " · Data: Pokémon Showdown & PokéAPI"
    em.set_footer(text=footer)
    return em


def dex_progress(user):
    udic = USERS[user.id]
    seen = set(udic.get("dex_seen", []))
    caught = set(udic.get("dex_caught", []))
    title = getattr(user, "display_name", None) or getattr(user, "name", "Trainer")
    pct = len(caught) / dex.MAX_DEX * 100
    em = discord.Embed(
        title=f"{title}'s Pokédex",
        description=f"✅ Caught **{len(caught)}** · 👁 Seen **{len(seen)}** · of {dex.MAX_DEX}\n{_bar(len(caught), dex.MAX_DEX, 20)} {pct:.1f}%",
        color=0xE12005,
    )
    for gen, (lo, hi) in dex.GENERATION_RANGES.items():
        total = hi - lo + 1
        c = len([n for n in caught if lo <= n <= hi])
        s = len([n for n in seen if lo <= n <= hi])
        em.add_field(name=f"Gen {gen}", value=f"{_bar(c, total, 8)}\n✅ {c} · 👁 {s} / {total}")
    em.set_footer(text="/dex pokemon: for an entry · /dexmissing to see what you still need")
    return em


def dex_missing(user, gen: Optional[int] = None, page: int = 1):
    udic = USERS[user.id]
    caught = set(udic.get("dex_caught", []))
    seen = set(udic.get("dex_seen", []))
    lo, hi = dex.GENERATION_RANGES.get(gen, (1, dex.MAX_DEX))
    missing = [n for n in range(lo, hi + 1) if n not in caught]
    per_page = 40
    pages = max(1, (len(missing) + per_page - 1) // per_page)
    page = max(1, min(page, pages))
    chunk = missing[(page - 1) * per_page: page * per_page]
    names = dex.num_index()
    lines = []
    for n in chunk:
        name = dex.species_data()[names[n]]["name"] if n in names and n in seen else HIDDEN_NAME
        lines.append(f"`#{n:04d}` {name}{' 👁' if n in seen else ''}")
    scope = f"Gen {gen}" if gen in dex.GENERATION_RANGES else "National Dex"
    em = discord.Embed(title=f"Missing from your {scope} ({len(missing)})", color=0xE12005)
    half = (len(lines) + 1) // 2
    if lines:
        em.add_field(name="​", value="\n".join(lines[:half]))
        em.add_field(name="​", value="\n".join(lines[half:]) or "​")
    else:
        em.description = "You've caught them all! 🎉"
    em.set_footer(text=f"Page {page}/{pages} · 👁 = seen · {HIDDEN_NAME} = not come across yet")
    return em


IV_JUDGE = ((31, "Best"), (30, "Fantastic"), (26, "Very Good"), (16, "Pretty Good"), (1, "Decent"), (0, "No Good"))


def _iv_judge(value: int) -> str:
    for threshold, word in IV_JUDGE:
        if value >= threshold:
            return word
    return "No Good"


def pokemon_summary(pokemon_instance: classes.Individual):
    mon = pokemon_instance
    species = mon.species
    title = f"{mon.get_title()} {mon.gender_symbol()}" + (" ✨" if mon.shiny else "")
    nature = dex.get_nature(mon.nature) or {}
    nature_text = mon.nature
    if nature.get("plus") and nature.get("plus") != nature.get("minus"):
        nature_text += f" (+{dex.STAT_NAMES[nature['plus']]} −{dex.STAT_NAMES[nature['minus']]})"
    ability = dex.get_ability(mon.ability) or {}
    hidden = " *(Hidden)*" if mon.ability == species.hidden_ability() else ""
    lines = [
        f"**Lv {mon.level}** · #{species.pokedex_number:04d} {species.name} · {dex.type_badge(species.types)}",
        f"**Nature:** {nature_text}",
        f"**Ability:** {mon.ability}{hidden}" + (f" — {ability.get('shortDesc')}" if ability.get("shortDesc") else ""),
        f"**Friendship:** {mon.friendship}/255",
    ]
    lines.append(f"**Tera Type:** {dex.TYPE_EMOJI.get(mon.tera_type, '')} {mon.tera_type}")
    if mon.held_item:
        item = ITEMS[mon.held_item] if mon.held_item in ITEMS else {"name": mon.held_item}
        lines.append(f"**Held item:** {item['name']}" + (f" — {item['description']}" if item.get("description") else ""))
    if mon.level < 100:
        lines.append(f"**Exp:** {mon.experience:,} ({mon.exp_to_next_level():,} to Lv {mon.level + 1})")
    else:
        lines.append(f"**Exp:** {mon.experience:,} (max level)")
    if mon.caught_at:
        when = datetime.datetime.fromtimestamp(mon.caught_at).strftime("%Y-%m-%d")
        ball = ITEMS[mon.ball]["name"] if mon.ball and mon.ball in ITEMS else "Poké Ball"
        article = "an" if ball[0].lower() in "aeiou" else "a"
        lines.append(f"**Caught:** {when} in {article} {ball}")
    em = discord.Embed(title=title, description="\n".join(lines), color=_type_color(species.types))

    stats = mon.get_stats()
    rows = ["Stat  Base  IV  EV   Total"]
    for key in STAT_ORDER:
        sd = classes.SD_KEY[key]
        arrow = " "
        if nature.get("plus") == sd and nature.get("minus") != sd:
            arrow = "↑"
        elif nature.get("minus") == sd and nature.get("plus") != sd:
            arrow = "↓"
        rows.append(f"{SHORT_LABELS[sd]}{arrow}  {species.base_stats[sd]:>3}  {mon.ivs[key]:>3} {mon.evs[key]:>3}  {stats[key]:>5}")
    em.add_field(name="Stats", value="```" + "\n".join(rows) + "```", inline=False)
    judge = " · ".join(f"{SHORT_LABELS[classes.SD_KEY[k]].strip()} {_iv_judge(mon.ivs[k])}" for k in STAT_ORDER)
    em.add_field(name=f"IVs: {mon.iv_total()}/186 ({mon.iv_percent():.1f}%)", value=judge, inline=False)
    em.add_field(name=f"EVs: {mon.total_evs()}/510", value="Gain EVs by defeating Pokémon or with `/train`.", inline=False)

    move_lines = []
    for move in mon.get_move_objects():
        bp = move.get("basePower") or "—"
        acc = "—" if move.get("accuracy") is True else f"{move.get('accuracy')}%"
        move_lines.append(f"{dex.TYPE_EMOJI.get(move['type'], '')} **{move['name']}** · {move['category']} · {bp} BP · {acc} · {move.get('pp')} PP")
    em.add_field(name="Moves", value="\n".join(move_lines) or "—", inline=False)
    em.set_image(url=species.naive_image(mon.shiny))
    em.set_thumbnail(url=species.battle_sprite(mon.shiny))
    return em


def movepool(mon: classes.Individual, index: int):
    em = discord.Embed(title=f"{mon.get_title()}'s moves", color=_type_color(mon.types))
    em.add_field(name="Known", value=", ".join(mon.get_move_names()) or "—", inline=False)
    ls = mon.species.learnset()
    now = []
    later = []
    for lvl, mv in ls.get("levelup", []):
        move = dex.get_move(mv)
        if not move:
            continue
        entry = f"`{'Evo' if lvl == 0 else f'Lv{lvl}':>5}` {move['name']}"
        (now if lvl <= mon.level else later).append(entry)
    em.add_field(name="Level-up (free with /learn)", value=_trim("\n".join(dict.fromkeys(now)) or "—"), inline=True)
    em.add_field(name="Learns later", value=_trim("\n".join(later[:20]) or "—"), inline=True)
    other = [dex.get_move(m)["name"] for m in ls.get("other", []) if dex.get_move(m)]
    em.add_field(name=f"TM / Tutor / Egg moves ({len(other)}) — 50 BP each", value=_trim(", ".join(other) or "—"), inline=False)
    em.set_footer(text="/learn to teach a move")
    return em


def move_info(move: dict):
    em = discord.Embed(title=f"{dex.TYPE_EMOJI.get(move['type'], '')} {move['name']}", color=TYPE_COLORS.get(move["type"], 0x888888))
    em.description = move.get("desc") or move.get("shortDesc") or ""
    em.add_field(name="Type", value=move["type"])
    em.add_field(name="Category", value=move["category"])
    em.add_field(name="Power", value=str(move.get("basePower") or "—"))
    em.add_field(name="Accuracy", value="—" if move.get("accuracy") is True else f"{move.get('accuracy')}%")
    em.add_field(name="PP", value=f"{move.get('pp')} (max {int(move.get('pp', 0) * 8 / 5)})")
    em.add_field(name="Priority", value=f"{move.get('priority', 0):+d}")
    flags = [f for f in move.get("flags", []) if f in ("contact", "sound", "punch", "bite", "pulse", "slicing", "powder", "bullet", "wind")]
    if flags:
        em.add_field(name="Flags", value=", ".join(flags))
    if move.get("isNonstandard") == "Past":
        em.set_footer(text="Not available in Scarlet/Violet, but usable here.")
    return em


def ability_info(ability: dict):
    em = discord.Embed(title=ability["name"], description=ability.get("desc") or ability.get("shortDesc", ""), color=0x7E57C2)
    holders = [s["name"] for s in dex.species_data().values() if ability["name"] in (s.get("abilities") or {}).values()]
    if holders:
        em.add_field(name=f"Pokémon with this ability ({len(holders)})", value=_trim(", ".join(holders)), inline=False)
    em.set_footer(text=f"Introduced in Gen {ability.get('gen', '?')}")
    return em


def type_info(types: List[str], title: str):
    em = discord.Embed(title=title, color=_type_color(types))
    em.add_field(name="Defending", value=_matchup_text(types), inline=False)
    if len(types) == 1:
        chart = dex.typechart().get(types[0], {})
        se = [t for t, m in chart.items() if m == 2]
        nve = [t for t, m in chart.items() if m == 0.5]
        immune = [t for t, m in chart.items() if m == 0]
        attack = []
        if se:
            attack.append("**Super effective vs:** " + " ".join(f"{dex.TYPE_EMOJI.get(t, '')}{t}" for t in se))
        if nve:
            attack.append("**Not very effective vs:** " + " ".join(f"{dex.TYPE_EMOJI.get(t, '')}{t}" for t in nve))
        if immune:
            attack.append("**No effect on:** " + " ".join(f"{dex.TYPE_EMOJI.get(t, '')}{t}" for t in immune))
        em.add_field(name="Attacking", value="\n".join(attack) or "—", inline=False)
    return em


############################
# interaction Embeds
############################

def shop(category: Optional[str] = None):
    CATEGORY_NAMES, items_in_category = economy.CATEGORY_NAMES, economy.items_in_category

    categories = [category] if category else ["ball", "medicine"]
    desc = "Buy with `/buy item: quantity:`."
    if not category:
        desc += ("\nMore: `/shop category:` Held items · Berries · Evolution items.\n"
                 "Give a held item or berry to a Pokémon with `/hold`.")
    em = discord.Embed(title="POKÉMART", description=desc, color=0xA0A1B0)
    em.set_thumbnail(url="https://i.pinimg.com/originals/05/51/f5/0551f506725ac1deeaa85d46f8b9a5fd.jpg")
    for cat in categories:
        lines = []
        for key in items_in_category(cat):
            item = ITEMS[key]
            emoji = BALL_EMOJI.get(key, {"medicine": "🧴", "evolution": "💎", "held": "🎽", "berry": "🫐",
                                       "mega": "🧬", "zcrystal": "💠"}.get(cat, "•"))
            if cat == "evolution":
                lines.append(f"{emoji} **{item['name']}** — {item['price']} BP")
            else:
                lines.append(f"{emoji} **{item['name']}** — {item['price']} BP\n{item.get('description', '')}")
        if lines:
            # Split long categories over several fields.
            chunk: List[str] = []
            part = 1
            for line in lines:
                if len("\n".join(chunk + [line])) > 1000:
                    em.add_field(name=f"{CATEGORY_NAMES.get(cat, cat)} {part}", value="\n".join(chunk), inline=False)
                    chunk, part = [], part + 1
                chunk.append(line)
            name = CATEGORY_NAMES.get(cat, cat) + (f" {part}" if part > 1 else "")
            em.add_field(name=name, value="\n".join(chunk), inline=False)
    return em


############################
# Pokemon Event Embeds
############################

def wild_encounter(pkmn, spawn=None):
    status = "" if pkmn.species.status == "Normal" else pkmn.species.status.upper() + " "
    if pkmn.shiny:
        status = "✨ SHINY "
    title = f"WILD {status}ENCOUNTER"
    badge = f"\n{spawn.badge()}" if spawn is not None else ""
    desc = (
        f"**A wild {pkmn.species.name} {pkmn.gender_symbol()} appeared!**\nLevel {pkmn.level} · {dex.type_badge(pkmn.types)}{badge}\n\n"
        "Press **Battle** to weaken it first (then throw balls from your Bag),\n"
        "or throw a ball right away!"
    )
    em = discord.Embed(title=title, description=desc, color=0xFFD700 if pkmn.shiny else _type_color(pkmn.types))
    em.set_image(url=pkmn.species.naive_image(pkmn.shiny))
    return em


def _format_party_block(participant: "BattleParticipant") -> str:
    if not participant.party:
        return "—"
    lines: List[str] = []
    for idx, mon in enumerate(participant.party, start=1):
        lines.append(f"{idx}. {mon.display()}")
        if len("\n".join(lines)) > 950:
            lines.append("…")
            break
    return "\n".join(lines)


def _chunk_log(lines: Iterable[str], limit: int = 1024) -> List[List[str]]:
    chunks: List[List[str]] = []
    current: List[str] = []
    current_len = 0
    for line in lines:
        line = line[:limit]
        addition = len(line) + 1
        if current and current_len + addition > limit:
            chunks.append(current)
            current = []
            current_len = 0
        current.append(line)
        current_len += addition
    if current:
        chunks.append(current)
    return chunks


def battle(result: "BattleResult"):
    challenger, opponent = result.participants
    if getattr(result, "caught", None) is not None:
        outcome = f"🎉 {challenger.name} caught {result.caught.display()}!"
    elif getattr(result, "forfeited_by", None):
        outcome = f"🏳️ {result.forfeited_by} forfeited."
        if result.winner is not None:
            outcome += f" {result.participants[result.winner].name} wins!"
    elif getattr(result, "fled", False):
        outcome = "🏃 Got away safely!"
    elif result.winner is None:
        outcome = "It's a draw!"
    else:
        outcome = f"🏆 {result.participants[result.winner].name} wins the battle!"
    battle_type = getattr(result, "title", None) or ("Trainer Battle" if result.battle_type == "trainer" else "Wild Battle")
    color = 0x3B82F6 if result.battle_type == "trainer" else 0x3BA55C
    desc = f"{challenger.name} vs {opponent.name}\n**{outcome}**\n{battle_type} · {result.rounds} turns"
    em = discord.Embed(title="Battle Results", description=desc, color=color)
    notes = getattr(result, "notes", None)
    if notes:
        em.add_field(name="Results", value=_trim("\n".join(notes)), inline=False)

    log_lines = [l for l in (result.log or []) if not l.startswith("**Turn")] or ["No events were recorded."]
    chunks = _chunk_log(log_lines)
    # Discord embeds max out at 6000 chars; keep the end of long battles.
    shown = chunks[-2:] if notes else chunks[-3:]
    for idx, chunk in enumerate(shown, start=len(chunks) - len(shown) + 1):
        em.add_field(name=f"Log {idx}/{len(chunks)}", value="\n".join(chunk), inline=False)

    em.add_field(name=f"{challenger.name}'s Party", value=_format_party_block(challenger), inline=True)
    em.add_field(name=f"{opponent.name}'s Party", value=_format_party_block(opponent), inline=True)

    if result.rewards:
        rewards_text = []
        for uid, delta in result.rewards.items():
            if delta == 0:
                continue
            name = challenger.name if uid == challenger.user_id else opponent.name if uid == opponent.user_id else f"Trainer {uid}"
            rewards_text.append(f"{name}: {'+' if delta >= 0 else ''}{delta} BP")
        if rewards_text:
            em.add_field(name="Rewards", value="\n".join(rewards_text), inline=False)

    if getattr(result, "experience_log", None):
        lines = []
        for uid, events in result.experience_log.items():
            lines.extend(events)
        if lines:
            em.add_field(name="Experience", value=_trim("\n".join(lines[:15])), inline=False)
    return em

############################
# Leaderboard Embeds
############################


def _all_users():
    """Every profile in the current scope (this server's, if it keeps separate profiles)."""
    return USERS.all_items()


def leaderboard(title, desc, sortingfunc, value_func, emoji, length=10, color=0x606170, keep=None):
    entries = [e for e in _all_users() if keep is None or keep(e)]
    sorted_udex = sorted(entries, key=sortingfunc, reverse=True)
    em = discord.Embed(title=title, description=desc, color=color)
    for rank, (uid, user) in enumerate(sorted_udex, start=1):
        display_name = user.get("name", f"User {uid}")
        value = value_func(uid, user)
        em.add_field(name=f"{rank}. {display_name}", value=f"{emoji} {value}", inline=False)
        if len(em.fields) == length:
            break
    if len(em.fields) == 0:
        em.add_field(name="No trainers found", value="Start chatting to appear on the leaderboard!", inline=False)
    return em


def leaderboard_bp():
    return leaderboard("RICHEST PLAYERS", "Who has the most BP?", lambda x: x[1].get("bp", 0),
                       lambda _uid, user: user.get("bp", 0), ":coin:")


def leaderboard_most_mons():
    return leaderboard("POKÉMON COLLECTORS", "Who has caught the most Pokémon?", lambda x: len(x[1].get("pokemon", [])),
                       lambda _uid, user: len(user.get("pokemon", [])), "<:poke:1092956340349046844>")


def leaderboard_dex():
    return leaderboard("POKÉDEX MASTERS", f"Most species caught (of {dex.MAX_DEX})", lambda x: len(x[1].get("dex_caught", [])),
                       lambda _uid, user: len(user.get("dex_caught", [])), "📖")


def leaderboard_wins():
    return leaderboard("BIGGEST FIGHTERS", "Most battles won", lambda x: user_wincount(x[1]),
                       lambda _uid, user: user_wincount(user), ":trophy:")


def leaderboard_wlr():
    return leaderboard("EXPERT BATTLERS", "Best win rate", lambda x: user_winlossratio(x[1]),
                       lambda _uid, user: f"{user_winlossratio(user):.2f}", ":lifter:")


def _ranked_games(user) -> int:
    r = user.get("ranked") or {}
    return r.get("wins", 0) + r.get("losses", 0) + r.get("draws", 0)


def leaderboard_ranked():
    import ranked
    return leaderboard(
        "RANKED LADDER", "Highest rating in ranked battles (`/battle ranked: True`)",
        lambda x: x[1]["ranked"]["rating"],
        lambda _uid, user: f"{ranked.tier_text(user['ranked']['rating'])} · {user['ranked']['wins']}W "
                           f"{user['ranked']['losses']}L",
        "📈", keep=lambda x: _ranked_games(x[1]) > 0, color=0xF1C40F)


def leaderboard_badges():
    def score(entry):
        league = entry[1].get("league", {})
        return (league.get("champion", 0), len(league.get("badges", [])))
    return leaderboard(
        "LEAGUE CHALLENGERS", "Most badges and Champion titles",
        score,
        lambda _uid, user: f"{len(user.get('league', {}).get('badges', []))} badges"
                           + (f" · 👑 ×{user['league']['champion']}" if user.get("league", {}).get("champion") else ""),
        "🏅", keep=lambda x: bool(x[1].get("league", {}).get("badges")))
