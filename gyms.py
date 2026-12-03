"""
Gym leaders, the Elite Four and the Champion: AI trainers that give players
a path to work through.

- Eight gyms, each with a type speciality and a badge. Gyms are taken in
  order; beaten gyms can be rematched for smaller rewards.
- With all eight badges the Pokémon League opens: four Elite Four members and
  the Champion, fought one after another with `/gym challenge league`.
  Losing sends you back to the first Elite Four member. Your team is healed
  between battles.
- Becoming Champion puts your team in the Hall of Fame (shown on /profile).

Leaders' teams are fixed, so players can plan for them; their movesets are
picked with classes.competitive_moveset.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import discord

from db import ITEMS, USERS

import battle
import classes
import dex
import economy
import guild_config
import users


@dataclass(frozen=True)
class Leader:
    key: str
    name: str
    title: str
    type: str
    badge: str
    emoji: str
    team: Tuple[Tuple[str, int, Optional[str]], ...]  # (species, level, held item)
    bp: int
    items: Tuple[Tuple[str, int], ...]
    intro: str
    defeat: str

    @property
    def level_cap(self) -> int:
        return max(level for _, level, _ in self.team)


GYMS: Tuple[Leader, ...] = (
    Leader("marisol", "Marisol", "Gym Leader", "Bug", "Chrysalis Badge", "🐛",
           (("nincada", 11, None), ("venonat", 12, None), ("pinsir", 14, "oranberry")),
           150, (("greatball", 5), ("silverpowder", 1)),
           "Little things grow into big things. Let's see how you've grown!",
           "You flew right past me. Take the Chrysalis Badge!"),
    Leader("dov", "Dov", "Gym Leader", "Rock", "Bedrock Badge", "🪨",
           (("roggenrola", 17, None), ("nosepass", 18, None), ("onix", 20, "oranberry")),
           210, (("greatball", 5), ("hardstone", 1)),
           "My Pokémon are as patient as stone. Can you crack them?",
           "Solid work. The Bedrock Badge is yours."),
    Leader("coralie", "Coralie", "Gym Leader", "Water", "Riptide Badge", "🌊",
           (("wingull", 23, None), ("frogadier", 24, None), ("floatzel", 26, "sitrusberry")),
           270, (("ultraball", 3), ("mysticwater", 1)),
           "Go with the flow, or get swept away!",
           "You rode the wave! Here's the Riptide Badge."),
    Leader("volta", "Volta", "Gym Leader", "Electric", "Dynamo Badge", "⚡",
           (("magneton", 30, None), ("luxio", 30, None), ("electabuzz", 31, None), ("ampharos", 32, "sitrusberry")),
           330, (("ultraball", 3), ("magnet", 1)),
           "Feel that buzz? That's my team charging up!",
           "Shocking! You've earned the Dynamo Badge."),
    Leader("sorrel", "Sorrel", "Gym Leader", "Grass", "Canopy Badge", "🌿",
           (("breloom", 35, None), ("victreebel", 36, None), ("tsareena", 37, "lumberry"),
            ("roserade", 38, "sitrusberry")),
           390, (("ultraball", 5), ("miracleseed", 1)),
           "Deep roots, strong branches. Show me yours.",
           "You've grown tall. Take the Canopy Badge."),
    Leader("kaito", "Kaito", "Gym Leader", "Fighting", "Iron Fist Badge", "🥊",
           (("hawlucha", 41, None), ("lucario", 42, "lucarionite"), ("machamp", 43, None),
            ("conkeldurr", 44, "sitrusberry")),
           450, (("ultraball", 5), ("blackbelt", 1)),
           "No tricks, no excuses. Just strength!",
           "A fair fight, and you won it. The Iron Fist Badge!"),
    Leader("morrow", "Morrow", "Gym Leader", "Ghost", "Lantern Badge", "🏮",
           (("banette", 46, None), ("mismagius", 47, "focussash"), ("chandelure", 48, None),
            ("dusknoir", 49, "leftovers"), ("gengar", 50, "gengarite")),
           510, (("ultraball", 5), ("spelltag", 1)),
           "Keep your lantern lit... the dark here bites.",
           "You found your way out. The Lantern Badge is yours."),
    Leader("seren", "Seren", "Gym Leader", "Dragon", "Wyrm Badge", "🐉",
           (("altaria", 52, None), ("flygon", 53, "choicescarf"), ("kingdra", 54, None),
            ("haxorus", 55, "lumberry"), ("garchomp", 56, "garchompite")),
           600, (("ultraball", 10), ("dragonfang", 1), ("lifeorb", 1)),
           "Only those with a dragon's heart pass this gym.",
           "Your heart roars like a dragon's. Take the Wyrm Badge. The League awaits!"),
)

LEAGUE: Tuple[Leader, ...] = (
    Leader("isolde", "Isolde", "Elite Four", "Ice", "", "❄️",
           (("glalie", 59, "glalitite"), ("walrein", 59, "leftovers"), ("froslass", 60, "focussash"),
            ("weavile", 61, "choiceband"), ("mamoswine", 62, "sitrusberry")),
           350, (("nevermeltice", 1),),
           "Welcome to the League. Your journey freezes here.",
           "Hmph. Warm hands, warmer heart. Go on."),
    Leader("brannock", "Brannock", "Elite Four", "Steel", "", "⚙️",
           (("skarmory", 61, "rockyhelmet"), ("bronzong", 61, "leftovers"), ("magnezone", 62, "choicespecs"),
            ("scizor", 63, "lifeorb"), ("metagross", 64, "metagrossite")),
           375, (("metalcoat", 1),),
           "Steel doesn't bend. Neither do I.",
           "You bent it anyway. Impressive."),
    Leader("nyx", "Nyx", "Elite Four", "Dark", "", "🌑",
           (("honchkrow", 63, None), ("krookodile", 63, "choicescarf"), ("umbreon", 64, "leftovers"),
            ("kingambit", 65, "lumberry"), ("hydreigon", 66, "darkiniumz")),
           400, (("blackglasses", 1),),
           "Everyone fears the dark. Let's find out why.",
           "You walked through the dark without flinching."),
    Leader("aurelia", "Aurelia", "Elite Four", "Psychic", "", "🔮",
           (("espeon", 65, None), ("alakazam", 66, "focussash"), ("togekiss", 66, "leftovers"),
            ("hatterene", 67, "lifeorb"), ("gardevoir", 68, "gardevoirite")),
           425, (("twistedspoon", 1),),
           "I already know how this ends. Do you?",
           "I didn't see that coming... The Champion is waiting."),
    Leader("caelum", "Caelum", "Champion", "Mixed", "", "👑",
           (("milotic", 68, "leftovers"), ("excadrill", 68, "focussash"), ("volcarona", 69, "lumberry"),
            ("gyarados", 69, "sitrusberry"), ("dragonite", 70, "lifeorb"), ("tyranitar", 71, "tyranitarite")),
           1000, (("ultraball", 10), ("leftovers", 1), ("choicescarf", 1)),
           "So you're the trainer everyone's talking about. Show me everything you've got!",
           "Incredible... You're the new Champion! Your team goes into the Hall of Fame."),
)

ALL_LEADERS: Dict[str, Leader] = {l.key: l for l in GYMS + LEAGUE}
REMATCH_SHARE = 0.3


# ---------------------------------------------------------------------------
# Player progress
# ---------------------------------------------------------------------------

def league_state(uid: int) -> dict:
    user = users.ensure_user_record(uid)
    state = user.setdefault("league", {})
    state.setdefault("badges", [])
    state.setdefault("e4", 0)
    state.setdefault("champion", 0)
    state.setdefault("hall_of_fame", [])
    return state


def _save(uid: int) -> None:
    USERS.save_item(uid)


def badges(uid: int) -> List[str]:
    if uid not in USERS:
        return []
    return [k for k in league_state(uid)["badges"] if k in ALL_LEADERS]


def next_gym(uid: int) -> Optional[Leader]:
    owned = set(badges(uid))
    for gym in GYMS:
        if gym.key not in owned:
            return gym
    return None


def badge_line(uid: int) -> str:
    owned = set(badges(uid))
    return "".join(g.emoji if g.key in owned else "▫️" for g in GYMS)


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------

def build_team(leader: Leader) -> List[classes.Individual]:
    team = []
    for species_id, level, item in leader.team:
        species = classes.Species.load_index(species_id)
        if species is None:
            continue
        rng = random.Random(f"{leader.key}-{species_id}")
        evs = {}
        if level >= 40:
            spread = sorted(classes.STAT_KEYS, key=lambda k: species.base_stats[classes.SD_KEY[k]], reverse=True)
            evs = {spread[0]: 252, spread[1]: 252, "hp": 4} if level >= 59 else {spread[0]: 128, spread[1]: 128}
        mon = classes.Individual(
            species, level=level, shiny=False,
            ivs={k: rng.randint(20 if level < 59 else 26, 31) for k in classes.STAT_KEYS},
            evs=evs,
            moveset=classes.competitive_moveset(species, level, rng),
            held_item=item,
            # Leaders Terastallize into their specialty type (their last Pokémon does it in battle)
            tera_type=leader.type if leader.type in dex.TYPE_EMOJI else None,
        )
        team.append(mon)
    return team


# ---------------------------------------------------------------------------
# Challenges
# ---------------------------------------------------------------------------

def resolve_target(uid: int, choice: Optional[str]) -> Tuple[Optional[Leader], str]:
    """Work out who the player is challenging. Returns (leader, error)."""
    owned = set(badges(uid))
    if choice in (None, "", "next"):
        gym = next_gym(uid)
        if gym is not None:
            return gym, ""
        choice = "league"
    if choice == "league":
        if len(owned & {g.key for g in GYMS}) < len(GYMS):
            return None, f"You need all {len(GYMS)} badges to enter the Pokémon League. Next up: **{next_gym(uid).name}**."
        step = league_state(uid)["e4"]
        return LEAGUE[min(step, len(LEAGUE) - 1)], ""
    leader = ALL_LEADERS.get(choice)
    if leader is None or leader in LEAGUE:
        return None, "I don't know that gym."
    index = GYMS.index(leader)
    if leader.key not in owned and index > 0 and GYMS[index - 1].key not in owned:
        return None, f"Gyms are taken in order. Beat **{next_gym(uid).name}** first."
    return leader, ""


async def challenge(interaction: discord.Interaction, choice: Optional[str]) -> Optional[str]:
    """Start a gym or League battle. Returns an error, or None once the battle is posted."""
    uid = interaction.user.id
    if battle.user_in_battle(uid):
        return "Finish your current battle first (or `/forfeit`)."
    party = users.get_party_members(uid)
    if not party:
        return "Set up a party with `/party add` before challenging a gym."
    leader, err = resolve_target(uid, choice)
    if err:
        return err
    team = build_team(leader)
    league = leader in LEAGUE
    rematch = leader.key in badges(uid)
    step = LEAGUE.index(leader) if league else None
    meta = {"leader": leader.key, "rematch": rematch, "league_step": step,
            "title": f"{leader.emoji} {leader.title} {leader.name}", "intro": f"{leader.name}: \"{leader.intro}\""}
    config = guild_config.get(interaction.guild_id) if interaction.guild_id else {}
    arena = None
    if interaction.guild is not None:
        arena = (interaction.guild.get_channel(config.get("gym_channel") or 0)
                 or interaction.guild.get_channel(config.get("battle_channel") or 0))
    arena = arena or interaction.channel
    me = battle.BattleParticipant(uid, interaction.user.display_name, party)
    ai = battle.BattleParticipant(None, f"{leader.title} {leader.name}", team)
    what = f"the Champion" if leader.title == "Champion" else f"{leader.title} {leader.name}"
    note = " (rematch)" if rematch and not league else ""
    await interaction.response.send_message(f"{leader.emoji} {interaction.user.mention} is challenging {what}{note}!")
    session = await battle.start_trainer_battle(arena, me, ai, mode="elite4" if league else "gym", meta=meta)
    if getattr(arena, "id", None) != interaction.channel_id and session.message is not None:
        await interaction.followup.send(f"The battle is on in {session.message.jump_url}", ephemeral=True)
    return None


def _give_items(uid: int, items: Sequence[Tuple[str, int]]) -> List[str]:
    out = []
    for key, qty in items:
        if key in ITEMS:
            economy.user_gain_item(uid, key, qty)
            out.append(f"{qty}× {ITEMS[key]['name']}")
    return out


def on_battle_end(session: "battle.BattleSession") -> List[str]:
    """battle.FINISH_HOOKS entry for gym and League battles."""
    leader = ALL_LEADERS.get(session.meta.get("leader"))
    player = session.participants[0]
    uid = player.user_id
    if leader is None or uid is None:
        return []
    won = session.engine.winner == 0
    state = league_state(uid)
    notes: List[str] = []
    if session.mode == "elite4":
        if not won:
            state["e4"] = 0
            _save(uid)
            return [f"{leader.name}: \"Come back stronger.\"", "Your League run is over. You'll start again from "
                    f"{LEAGUE[0].title} {LEAGUE[0].name}."]
        users.adjust_bp(uid, leader.bp)
        gifts = _give_items(uid, leader.items)
        notes.append(f"{leader.name}: \"{leader.defeat}\"")
        notes.append(f"🪙 +{leader.bp} BP" + (f" · 🎁 {', '.join(gifts)}" if gifts else ""))
        step = LEAGUE.index(leader)
        if step < len(LEAGUE) - 1:
            state["e4"] = step + 1
            nxt = LEAGUE[step + 1]
            notes.append(f"Next: **{nxt.title} {nxt.name}**. Use `/gym challenge leader: Pokémon League` to continue.")
        else:
            state["e4"] = 0
            state["champion"] += 1
            team = [m.individual.display() for m in session.engine.sides[0].mons]
            state["hall_of_fame"] = (state["hall_of_fame"] + [{"date": time.time(), "team": team}])[-10:]
            notes.append(f"🏆 **{player.name} is the Champion!** (Hall of Fame entry #{state['champion']})")
        _save(uid)
        return notes

    if not won:
        return [f"{leader.name}: \"Train up and come back anytime.\""]
    rematch = leader.key in state["badges"]
    if rematch:
        bp = int(leader.bp * REMATCH_SHARE)
        users.adjust_bp(uid, bp)
        return [f"{leader.name}: \"{leader.defeat}\"", f"🪙 +{bp} BP (rematch)"]
    state["badges"].append(leader.key)
    _save(uid)
    users.adjust_bp(uid, leader.bp)
    gifts = _give_items(uid, leader.items)
    notes = [f"{leader.name}: \"{leader.defeat}\"", f"{leader.emoji} **{player.name} earned the {leader.badge}!**",
             f"🪙 +{leader.bp} BP" + (f" · 🎁 {', '.join(gifts)}" if gifts else "")]
    nxt = next_gym(uid)
    notes.append(f"Next gym: **{nxt.name}** ({nxt.type})." if nxt else
                 "You have all 8 badges! Challenge the Pokémon League with `/gym challenge`.")
    return notes


battle.FINISH_HOOKS["gym"] = on_battle_end
battle.FINISH_HOOKS["elite4"] = on_battle_end


# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------

def _team_preview(leader: Leader) -> str:
    return " · ".join(f"{dex.get_species(s)['name']} {lvl}" for s, lvl, _ in leader.team if dex.get_species(s))


def gyms_embed(member) -> discord.Embed:
    uid = member.id
    owned = set(badges(uid))
    state = league_state(uid) if uid in USERS else {"e4": 0, "champion": 0}
    em = discord.Embed(title=f"🏟️ Gyms & Pokémon League — {member.display_name}", color=0xE67E22)
    em.description = f"Badges: {badge_line(uid)} ({len(owned & {g.key for g in GYMS})}/{len(GYMS)})"
    nxt = next_gym(uid)
    lines = []
    for i, gym in enumerate(GYMS, start=1):
        if gym.key in owned:
            mark = "✅"
        elif gym is nxt:
            mark = "➡️"
        else:
            mark = "🔒"
        lines.append(f"{mark} **{i}. {gym.name}** {dex.TYPE_EMOJI.get(gym.type, '')}{gym.type} · up to Lv{gym.level_cap}"
                     f" · {gym.badge}")
    em.add_field(name="Gyms", value="\n".join(lines), inline=False)
    league_lines = []
    for i, member_ in enumerate(LEAGUE):
        current = len(owned) >= len(GYMS) and state["e4"] == i
        mark = "➡️" if current else "▫️"
        league_lines.append(f"{mark} **{member_.title} {member_.name}** "
                            f"{dex.TYPE_EMOJI.get(member_.type, '🌟')}{member_.type} · up to Lv{member_.level_cap}")
    if state.get("champion"):
        league_lines.append(f"👑 You've become Champion **{state['champion']}** time(s)!")
    em.add_field(name="Pokémon League (needs 8 badges, battles in a row)", value="\n".join(league_lines), inline=False)
    target = nxt or LEAGUE[min(state["e4"], len(LEAGUE) - 1)]
    em.add_field(name=f"Up next: {target.title} {target.name}", value=_team_preview(target), inline=False)
    em.set_footer(text="Use /gym challenge to battle. Beaten gyms can be rematched for extra BP.")
    return em
