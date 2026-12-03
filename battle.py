"""
Interactive Discord battles built on battle_engine.

Controls (reactions on the battle message):
  1️⃣-4️⃣  use a move (default mode)
  🔄      switch mode: then 1️⃣-6️⃣ picks a party slot
  🎒      bag mode: then 1️⃣-6️⃣ picks an item (potions, status heals, Poké Balls in wild battles)
  ⚔️      back to move selection
  🏃      run (wild battles only)
`!forfeit` ends a battle you're stuck in.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

import discord

from discobot_modules import emoji_actions
from discobot_modules.emoji_actions import Emoji_Action, ea_response

from db import ITEMS

import battle_engine as be
import classes
import dex
import economy
import embeds
import users

BATTLE_ITEMS = ("potion", "superpotion", "hyperpotion", "fullheal", "pokeball", "greatball", "ultraball")
IDLE_TIMEOUT = 15 * 60


@dataclass
class BattleParticipant:
    user_id: Optional[int]
    name: str
    party: Sequence[classes.Individual]


@dataclass
class BattleResult:
    participants: tuple
    winner: Optional[int]
    rounds: int
    log: List[str] = field(default_factory=list)
    battle_type: str = "wild"
    rewards: Dict[int, int] = field(default_factory=dict)
    experience_log: Dict[int, List[str]] = field(default_factory=dict)
    caught: Optional[classes.Individual] = None
    fled: bool = False
    forfeited_by: Optional[str] = None


ACTIVE_SESSIONS: Dict[int, "BattleSession"] = {}
USER_SESSIONS: Dict[int, "BattleSession"] = {}


def user_in_battle(user_id: int) -> bool:
    session = USER_SESSIONS.get(user_id)
    if not session:
        return False
    if session.finished or time.time() - session.last_activity > IDLE_TIMEOUT:
        session._unregister()
        return False
    return True


class BattleSession:
    MENU_EMOJIS = {"⚔️": "move", "🔄": "switch", "🎒": "item", "🏃": "run"}
    NUMBER_EMOJIS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣"]

    def __init__(self, channel, challenger: BattleParticipant, opponent: BattleParticipant,
                 battle_type: str = "trainer", level: Optional[int] = None) -> None:
        self.channel = channel
        self.participants = (challenger, opponent)
        self.battle_type = battle_type
        self.level = level
        self.engine = be.BattleEngine(
            be.Side(challenger.name, challenger.user_id, challenger.party, level),
            be.Side(opponent.name, opponent.user_id, opponent.party, level),
            battle_type,
            spend_item=lambda uid, key: economy.user_spend_item(uid, key, 1),
            item_lookup=lambda key: ITEMS[key] if key in ITEMS else {"name": key},
        )
        self.modes: List[str] = ["move", "move"]
        self.pending: Dict[int, be.Action] = {}
        self.item_options: Dict[int, List[str]] = {0: [], 1: []}
        self.last_log: List[str] = []
        self.notice: List[str] = ["", ""]
        self.message: Optional[discord.Message] = None
        self.finished = False
        self.result: Optional[BattleResult] = None
        self.last_activity = time.time()

    # ------------------------------------------------------------------ setup
    async def start(self) -> None:
        self.last_log = self.engine.start()
        self.message = await self.channel.send(embed=self._build_embed())
        ACTIVE_SESSIONS[self.message.id] = self
        for p in self.participants:
            if p.user_id is not None:
                USER_SESSIONS[p.user_id] = self
        actions: List[Emoji_Action] = []
        for emoji, action in self.MENU_EMOJIS.items():
            if action == "run" and self.battle_type != "wild":
                continue
            actions.append(Emoji_Action(emoji, action, _menu_callback, args=(self, action), pass_user=True))
        for idx, emoji in enumerate(self.NUMBER_EMOJIS):
            actions.append(Emoji_Action(emoji, f"option_{idx + 1}", _number_callback, args=(self, idx), pass_user=True))
        await emoji_actions.action_button_list(self.message, actions)
        await self._advance()

    def _unregister(self) -> None:
        if self.message:
            ACTIVE_SESSIONS.pop(self.message.id, None)
            emoji_actions.active_actions.pop(str(self.message.id), None)
        for p in self.participants:
            if p.user_id is not None and USER_SESSIONS.get(p.user_id) is self:
                USER_SESSIONS.pop(p.user_id, None)

    def _side_for(self, user_id: int) -> Optional[int]:
        for idx, p in enumerate(self.participants):
            if p.user_id == user_id:
                return idx
        return None

    # --------------------------------------------------------------- input
    async def on_menu_action(self, action: str, user) -> ea_response:
        idx = self._side_for(user.id)
        if self.finished or idx is None:
            return ea_response(complete_action=False)
        self.last_activity = time.time()
        side = self.engine.sides[idx]
        if self.modes[idx] in ("ready", "forced_switch"):
            return ea_response(complete_action=False)
        if action == "move":
            self.modes[idx] = "move"
        elif action == "switch":
            if not any(side.can_switch_to(i) for i in range(len(side.mons))):
                self.notice[idx] = "No other Pokémon can battle!"
            else:
                self.modes[idx] = "switch"
        elif action == "item":
            options = [k for k in BATTLE_ITEMS if _item_count(user.id, k) > 0]
            if self.battle_type != "wild":
                options = [k for k in options if "catch_rate" not in ITEMS[k]]
            if not options:
                self.notice[idx] = "Your bag has nothing usable here. Buy items with `!shop`."
            else:
                self.item_options[idx] = options
                self.modes[idx] = "item"
        elif action == "run":
            await self._queue(idx, be.Action("run"))
            return ea_response(complete_action=False)
        await self._refresh()
        return ea_response(complete_action=False)

    async def on_number(self, index: int, user) -> ea_response:
        idx = self._side_for(user.id)
        if self.finished or idx is None:
            return ea_response(complete_action=False)
        self.last_activity = time.time()
        side = self.engine.sides[idx]
        mode = self.modes[idx]
        self.notice[idx] = ""
        if mode == "forced_switch":
            if not side.can_switch_to(index):
                self.notice[idx] = "Pick a healthy Pokémon from your party."
                await self._refresh()
            else:
                self.last_log += self.engine.forced_switch(idx, index)
                self.modes[idx] = "move"
                await self._advance()
            return ea_response(complete_action=False)
        if mode == "move":
            moves = side.active.moves()
            if not self.engine.usable_moves(idx):
                await self._queue(idx, be.Action("move", move_id="struggle"))
            elif index >= len(moves):
                self.notice[idx] = "That move slot is empty."
                await self._refresh()
            elif side.active.pp.get(moves[index]["id"], 0) <= 0:
                self.notice[idx] = f"{moves[index]['name']} is out of PP!"
                await self._refresh()
            else:
                await self._queue(idx, be.Action("move", move_id=moves[index]["id"]))
        elif mode == "switch":
            if not side.can_switch_to(index):
                self.notice[idx] = "You can't switch to that slot."
                await self._refresh()
            else:
                await self._queue(idx, be.Action("switch", slot=index))
        elif mode == "item":
            options = self.item_options.get(idx, [])
            if index >= len(options):
                self.notice[idx] = "That item slot is empty."
                await self._refresh()
            else:
                await self._queue(idx, be.Action("item", item_key=options[index]))
        return ea_response(complete_action=False)

    async def _queue(self, idx: int, action: be.Action) -> None:
        self.pending[idx] = action
        self.modes[idx] = "ready"
        await self._advance()

    # ---------------------------------------------------------- turn engine
    async def _advance(self) -> None:
        """Fill in AI/locked actions, resolve turns and forced switches until we need player input."""
        engine = self.engine
        for _ in range(20):  # guard against loops
            if engine.finished:
                break
            # Forced switches first (they don't use a turn).
            waiting_switch = False
            for idx in engine.pending_forced_switches():
                if engine.sides[idx].is_ai:
                    self.last_log += engine.ai_forced_switch(idx)
                else:
                    self.modes[idx] = "forced_switch"
                    waiting_switch = True
            if waiting_switch:
                break
            for idx, side in enumerate(engine.sides):
                if idx in self.pending:
                    continue
                if side.is_ai:
                    self.pending[idx] = engine.choose_ai_action(idx)
                else:
                    locked = engine.locked_action(idx)
                    if locked:
                        self.pending[idx] = locked
                        self.modes[idx] = "ready"
                    elif self.modes[idx] == "ready":
                        self.modes[idx] = "move"
            if len(self.pending) < 2:
                break
            self.last_log = engine.run_turn(self.pending)
            self.pending = {}
            for idx in (0, 1):
                if self.modes[idx] != "forced_switch":
                    self.modes[idx] = "move"
        if engine.finished:
            await self._conclude()
        else:
            await self._refresh()

    async def forfeit(self, user_id: int) -> bool:
        idx = self._side_for(user_id)
        if idx is None or self.finished:
            return False
        self.engine.finished = True
        self.engine.winner = 1 - idx if self.battle_type == "trainer" else None
        self.engine.fled = self.battle_type == "wild"
        await self._conclude(forfeited_by=self.participants[idx].name)
        return True

    # ---------------------------------------------------------------- output
    def _side_text(self, idx: int) -> str:
        side = self.engine.sides[idx]
        mon = side.active
        status = f" `{mon.status_tag()}`" if mon.status else ""
        boosts = " ".join(f"{be.BOOST_NAMES[s]} {v:+d}" for s, v in mon.boosts.items() if v)
        party = "".join("🔴" if m.fainted else "🟢" for m in side.mons)
        lines = [
            f"**{mon.individual.display()}**{status}",
            f"{dex.type_badge(mon.types)} · {mon.ability}",
            f"{mon.hp_bar()} {mon.hp}/{mon.max_hp} HP",
        ]
        if boosts:
            lines.append(f"*{boosts}*")
        if mon.confusion:
            lines.append("*Confused*")
        lines.append(f"Party: {party}")
        return "\n".join(lines)

    def _controls_text(self, idx: int) -> Optional[str]:
        side = self.engine.sides[idx]
        if side.is_ai:
            return None
        mode = self.modes[idx]
        mon = side.active
        lines: List[str] = []
        if mode == "ready":
            lines.append("✅ Action chosen. Waiting for the other trainer…")
        elif mode == "forced_switch" or mode == "switch":
            lines.append("**Choose a Pokémon to send out:**" if mode == "forced_switch" else "**Switch to:** (⚔️ to go back)")
            for i, m in enumerate(side.mons):
                marker = "▶️ " if i == side.active_index else ""
                state = "fainted" if m.fainted else f"{m.hp}/{m.max_hp} HP"
                lines.append(f"{self.NUMBER_EMOJIS[i]} {marker}{m.individual.display()} — {state}")
        elif mode == "item":
            lines.append("**Bag:** (⚔️ to go back)")
            for i, key in enumerate(self.item_options.get(idx, [])):
                lines.append(f"{self.NUMBER_EMOJIS[i]} {ITEMS[key]['name']} ×{_item_count(side.user_id, key)}")
        else:
            for i, move in enumerate(mon.moves()):
                pp = mon.pp.get(move["id"], 0)
                bp = move.get("basePower") or "—"
                lines.append(f"{self.NUMBER_EMOJIS[i]} **{move['name']}** {dex.TYPE_EMOJI.get(move['type'], '')} {move['category']} · {bp} BP · {pp} PP")
            if not self.engine.usable_moves(idx):
                lines.append("Out of PP! Pick any number to Struggle.")
            extra = "🔄 switch · 🎒 bag" + (" · 🏃 run" if self.battle_type == "wild" else "")
            lines.append(extra)
        if self.notice[idx]:
            lines.append(f"⚠️ {self.notice[idx]}")
        return "\n".join(lines)

    def _build_embed(self) -> discord.Embed:
        title = "⚔️ Trainer Battle" if self.battle_type == "trainer" else "🌿 Wild Battle"
        if self.level:
            title += f" (all Pokémon at Lv{self.level})"
        em = discord.Embed(title=title, color=0x5B6EE1 if self.battle_type == "trainer" else 0x3BA55C)
        weather = {"sun": "☀️ Harsh sunlight", "rain": "🌧️ Rain", "sand": "🌪️ Sandstorm", "snow": "🌨️ Snow"}
        desc = f"Turn {self.engine.turn}"
        if self.engine.weather:
            desc += f" · {weather[self.engine.weather]}"
        em.description = desc
        for idx, p in enumerate(self.participants):
            em.add_field(name=p.name, value=self._side_text(idx), inline=True)
        log = "\n".join(self.last_log)
        if log:
            em.add_field(name="Battle log", value=_trim(log), inline=False)
        for idx, p in enumerate(self.participants):
            controls = self._controls_text(idx)
            if controls:
                em.add_field(name=f"{p.name}'s controls", value=_trim(controls), inline=False)
        foe = self.engine.sides[1].active
        em.set_thumbnail(url=foe.individual.species.naive_image(foe.individual.shiny))
        em.set_footer(text="Pick moves with 1️⃣-4️⃣ · `!forfeit` to give up")
        return em

    async def _refresh(self) -> None:
        if self.message and not self.finished:
            try:
                await self.message.edit(embed=self._build_embed())
            except discord.HTTPException:
                pass

    # ------------------------------------------------------------- endings
    async def _conclude(self, forfeited_by: Optional[str] = None) -> None:
        if self.finished:
            return
        self.finished = True
        engine = self.engine
        rewards = self._distribute_bp()
        exp_log = self._award_experience()
        caught = None
        if engine.caught is not None:
            catcher = self.participants[engine.winner]
            caught = engine.caught
            caught.mark_caught(engine.caught_ball or "pokeball")
            users.catch_pokemon(catcher.user_id, caught)
        self._record_dex()
        self._record_battles()
        self.result = BattleResult(
            participants=self.participants,
            winner=engine.winner,
            rounds=engine.turn - 1,
            log=engine.log,
            battle_type=self.battle_type,
            rewards=rewards,
            experience_log=exp_log,
            caught=caught,
            fled=engine.fled,
            forfeited_by=forfeited_by,
        )
        self._unregister()
        if self.message:
            try:
                await self.message.clear_reactions()
            except discord.HTTPException:
                pass
            await self.message.edit(embed=embeds.battle(self.result))

    def _distribute_bp(self) -> Dict[int, int]:
        engine = self.engine
        a, b = self.participants
        rewards: Dict[int, int] = {}
        if engine.caught is not None or engine.fled:
            return rewards
        if self.battle_type == "trainer":
            if engine.winner is None:
                rewards = {a.user_id: 2, b.user_id: 2}
            else:
                winner = self.participants[engine.winner]
                loser = self.participants[1 - engine.winner]
                rewards = {winner.user_id: 5, loser.user_id: 1}
        elif engine.winner is not None and self.participants[engine.winner].user_id is not None:
            rewards = {self.participants[engine.winner].user_id: 3}
        for uid, amount in rewards.items():
            if uid is not None:
                users.adjust_bp(uid, amount)
        return {uid: amt for uid, amt in rewards.items() if uid is not None}

    def _award_experience(self) -> Dict[int, List[str]]:
        log: Dict[int, List[str]] = {}
        awards = self.engine.experience_awards()
        for idx, side in enumerate(self.engine.sides):
            uid = side.user_id
            if uid is None:
                continue
            events: List[str] = []
            gained: Dict[int, int] = {}
            for mon, exp, ev_yield in awards.get(idx, []):
                key = id(mon)
                gained[key] = gained.get(key, 0) + exp
                mon.individual.add_evs(ev_yield)
            for mon in side.mons:
                if mon.participated:
                    mon.individual.friendship = min(classes.MAX_FRIENDSHIP, mon.individual.friendship + 1)
                exp = gained.get(id(mon), 0)
                if exp:
                    result = mon.individual.gain_experience(exp)
                    events.append(f"{mon.individual.get_name()} gained {exp} Exp.")
                    for msg in result["level"] + result["evolution"] + result["moves"]:
                        events.append(f"{mon.individual.get_name()} {msg}" if not msg[0].isupper() else msg)
            users.save_battle_party(uid, [m.individual for m in side.mons])
            for mon in side.mons:
                users.mark_caught_species(uid, mon.individual.species)
            if events:
                log[uid] = events
        return log

    def _record_dex(self) -> None:
        for idx, side in enumerate(self.engine.sides):
            if side.user_id is None:
                continue
            foes = self.engine.sides[1 - idx].mons
            seen = [m.individual.species for m in foes if m.participated]
            users.mark_seen(side.user_id, seen)

    def _record_battles(self) -> None:
        engine = self.engine
        for idx, p in enumerate(self.participants):
            if p.user_id is None:
                continue
            if engine.fled or engine.winner is None:
                outcome = "draw"
            else:
                outcome = "win" if engine.winner == idx else "loss"
            other = self.participants[1 - idx]
            context = {"type": self.battle_type}
            if self.battle_type == "trainer" and other.user_id:
                context["opponent"] = other.user_id
            elif other.party:
                wild = other.party[0]
                context.update({"pokemon": wild.species.pokedex_number, "name": wild.species.name})
            if engine.caught is not None:
                outcome = "catch"
            users.record_battle(p.user_id, outcome, context)


def _item_count(uid: Optional[int], key: str) -> int:
    if uid is None:
        return 0
    try:
        return economy.user_item_count(uid, key)
    except Exception:
        return 0


def _trim(text: str, limit: int = 1024) -> str:
    if len(text) <= limit:
        return text
    return "…" + text[-(limit - 1):]


async def start_trainer_battle(message, challenger_id, challenger_name, challenger_party,
                               opponent_id, opponent_name, opponent_party, level: Optional[int] = None) -> None:
    challenger = BattleParticipant(challenger_id, challenger_name, challenger_party)
    opponent = BattleParticipant(opponent_id, opponent_name, opponent_party)
    session = BattleSession(message.channel, challenger, opponent, "trainer", level)
    await session.start()


async def start_wild_battle(channel, trainer_id, trainer_name, party, wild: classes.Individual) -> None:
    challenger = BattleParticipant(trainer_id, trainer_name, party)
    opponent = BattleParticipant(None, f"Wild {wild.species.name}", [wild])
    session = BattleSession(channel, challenger, opponent, "wild")
    await session.start()


async def forfeit(user_id: int) -> bool:
    session = USER_SESSIONS.get(user_id)
    if not session:
        return False
    return await session.forfeit(user_id)


async def _menu_callback(payload) -> ea_response:
    (session, action), user = payload
    return await session.on_menu_action(action, user)


async def _number_callback(payload) -> ea_response:
    (session, index), user = payload
    return await session.on_number(index, user)
