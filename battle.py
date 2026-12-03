"""
Interactive Discord battles built on battle_engine, controlled with buttons.

The public battle message has Fight / Switch / Bag / Run / Forfeit buttons.
Pressing one opens a menu only you can see (so your opponent can't see
your choice). Recharge turns and two-turn moves are handled automatically.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

import discord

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


async def _ephemeral(interaction: discord.Interaction, content: str = None, **kwargs) -> None:
    if interaction.response.is_done():
        await interaction.followup.send(content, ephemeral=True, **kwargs)
    else:
        await interaction.response.send_message(content, ephemeral=True, **kwargs)


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

class BattleView(discord.ui.View):
    """Buttons on the public battle message."""

    def __init__(self, session: "BattleSession"):
        super().__init__(timeout=None)
        self.session = session
        if session.battle_type != "wild":
            self.remove_item(self.run_button)

    @discord.ui.button(label="Fight", emoji="⚔️", style=discord.ButtonStyle.danger)
    async def fight_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.session.open_menu(interaction, "fight")

    @discord.ui.button(label="Pokémon", emoji="🔄", style=discord.ButtonStyle.primary)
    async def switch_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.session.open_menu(interaction, "switch")

    @discord.ui.button(label="Bag", emoji="🎒", style=discord.ButtonStyle.success)
    async def bag_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.session.open_menu(interaction, "bag")

    @discord.ui.button(label="Run", emoji="🏃", style=discord.ButtonStyle.secondary)
    async def run_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.session.open_menu(interaction, "run")

    @discord.ui.button(label="Forfeit", emoji="🏳️", style=discord.ButtonStyle.secondary)
    async def forfeit_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.session.open_menu(interaction, "forfeit")


class ActionMenu(discord.ui.View):
    """An ephemeral menu for one player. Goes stale when the turn moves on."""

    def __init__(self, session: "BattleSession", idx: int):
        super().__init__(timeout=180)
        self.session = session
        self.idx = idx
        self.turn = session.engine.turn
        self.mode = session.modes[idx]

    def stale(self) -> bool:
        s = self.session
        return s.finished or s.engine.turn != self.turn or s.modes[self.idx] != self.mode

    async def choose(self, interaction: discord.Interaction, action: Optional[be.Action], label: str) -> None:
        if self.stale():
            await interaction.response.edit_message(content="This menu is out of date. Use the buttons on the battle again.",
                                                    embed=None, view=None)
            return
        await interaction.response.edit_message(content=f"✅ {label}", embed=None, view=None)
        await self.session.submit(self.idx, action)


class MoveMenu(ActionMenu):
    def __init__(self, session: "BattleSession", idx: int):
        super().__init__(session, idx)
        mon = session.engine.sides[idx].active
        usable = session.engine.usable_moves(idx)
        for move in mon.moves():
            pp = mon.pp.get(move["id"], 0)
            button = discord.ui.Button(
                label=f"{move['name']} · {pp} PP"[:80],
                emoji=dex.TYPE_EMOJI.get(move["type"]) or None,
                style=discord.ButtonStyle.primary if move["category"] != "Status" else discord.ButtonStyle.secondary,
                disabled=pp <= 0,
            )
            button.callback = self._make(move)
            self.add_item(button)
        if not usable:
            struggle = discord.ui.Button(label="Struggle", style=discord.ButtonStyle.danger)
            struggle.callback = self._make(dex.get_move("struggle"))
            self.add_item(struggle)

    def _make(self, move: dict):
        async def callback(interaction: discord.Interaction):
            await self.choose(interaction, be.Action("move", move_id=move["id"]), f"You chose **{move['name']}**.")
        return callback


class PartyMenu(ActionMenu):
    def __init__(self, session: "BattleSession", idx: int):
        super().__init__(session, idx)
        side = session.engine.sides[idx]
        for slot, mon in enumerate(side.mons):
            state = "fainted" if mon.fainted else f"{mon.hp}/{mon.max_hp} HP"
            button = discord.ui.Button(
                label=f"{mon.individual.get_name()} Lv{mon.level} · {state}"[:80],
                style=discord.ButtonStyle.success if side.can_switch_to(slot) else discord.ButtonStyle.secondary,
                disabled=not side.can_switch_to(slot),
                row=slot // 3,
            )
            button.callback = self._make(slot, mon)
            self.add_item(button)

    def _make(self, slot: int, mon: be.BattleMon):
        async def callback(interaction: discord.Interaction):
            await self.choose(interaction, be.Action("switch", slot=slot), f"Go, **{mon.individual.get_name()}**!")
        return callback


class BagMenu(ActionMenu):
    def __init__(self, session: "BattleSession", idx: int, options: List[str], uid: int):
        super().__init__(session, idx)
        select = discord.ui.Select(
            placeholder="Choose an item…",
            options=[
                discord.SelectOption(label=f"{ITEMS[k]['name']} ×{_item_count(uid, k)}", value=k,
                                     description=ITEMS[k].get("description", "")[:100])
                for k in options
            ],
        )
        select.callback = self._make(select)
        self.add_item(select)

    def _make(self, select: discord.ui.Select):
        async def callback(interaction: discord.Interaction):
            key = select.values[0]
            await self.choose(interaction, be.Action("item", item_key=key), f"You used a **{ITEMS[key]['name']}**.")
        return callback


class ConfirmForfeit(ActionMenu):
    @discord.ui.button(label="Yes, forfeit", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.session.finished:
            await interaction.response.edit_message(content="The battle is already over.", view=None)
            return
        await interaction.response.edit_message(content="🏳️ You forfeited.", view=None)
        await self.session.forfeit(interaction.user.id)

    @discord.ui.button(label="Keep battling", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Keep it up!", view=None)


# ---------------------------------------------------------------------------
# Session
# ---------------------------------------------------------------------------

class BattleSession:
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
        self.last_log: List[str] = []
        self.message: Optional[discord.Message] = None
        self.view: Optional[BattleView] = None
        self.finished = False
        self.result: Optional[BattleResult] = None
        self.last_activity = time.time()

    async def start(self) -> discord.Message:
        self.last_log = self.engine.start()
        self.view = BattleView(self)
        mentions = " ".join(f"<@{p.user_id}>" for p in self.participants if p.user_id is not None)
        self.message = await self.channel.send(mentions, embed=self._build_embed(), view=self.view)
        ACTIVE_SESSIONS[self.message.id] = self
        for p in self.participants:
            if p.user_id is not None:
                USER_SESSIONS[p.user_id] = self
        await self._advance()
        return self.message

    def _unregister(self) -> None:
        if self.message:
            ACTIVE_SESSIONS.pop(self.message.id, None)
        if self.view:
            self.view.stop()
        for p in self.participants:
            if p.user_id is not None and USER_SESSIONS.get(p.user_id) is self:
                USER_SESSIONS.pop(p.user_id, None)

    def _side_for(self, user_id: int) -> Optional[int]:
        for idx, p in enumerate(self.participants):
            if p.user_id == user_id:
                return idx
        return None

    # --------------------------------------------------------------- input
    async def open_menu(self, interaction: discord.Interaction, kind: str) -> None:
        idx = self._side_for(interaction.user.id)
        if idx is None:
            await _ephemeral(interaction, "This isn't your battle! Start your own with `/battle`.")
            return
        if self.finished:
            await _ephemeral(interaction, "This battle is over.")
            return
        self.last_activity = time.time()
        side = self.engine.sides[idx]
        mode = self.modes[idx]
        if kind == "forfeit":
            await _ephemeral(interaction, "Are you sure you want to forfeit?", view=ConfirmForfeit(self, idx))
            return
        if mode == "ready":
            await _ephemeral(interaction, "You've already chosen. Waiting for the other trainer…")
            return
        if mode == "forced_switch" or kind == "switch":
            if not any(side.can_switch_to(i) for i in range(len(side.mons))):
                await _ephemeral(interaction, "You have no other Pokémon that can battle!")
                return
            prompt = "Choose your next Pokémon:" if mode == "forced_switch" else "Switch to which Pokémon?"
            await _ephemeral(interaction, prompt, view=PartyMenu(self, idx))
            return
        if kind == "fight":
            mon = side.active
            lines = []
            for move in mon.moves():
                bp = move.get("basePower") or "—"
                acc = "—" if move.get("accuracy") is True else f"{move.get('accuracy')}%"
                eff = ""
                foe = self.engine.sides[1 - idx].active
                if move["category"] != "Status" and not foe.fainted:
                    mult = dex.type_effectiveness(move["type"], foe.types)
                    eff = {0: " · ❌ no effect", 0.25: " · ⬇️ not very effective", 0.5: " · ⬇️ not very effective",
                           2: " · ⬆️ super effective", 4: " · ⬆️ super effective"}.get(mult, "")
                lines.append(f"{dex.TYPE_EMOJI.get(move['type'], '')} **{move['name']}** · {move['category']} · {bp} BP · {acc}{eff}")
            embed = discord.Embed(title=f"What will {mon.name} do?", description="\n".join(lines), color=0xE12005)
            await _ephemeral(interaction, embed=embed, view=MoveMenu(self, idx))
        elif kind == "bag":
            options = [k for k in BATTLE_ITEMS if k in ITEMS and _item_count(interaction.user.id, k) > 0]
            if self.battle_type != "wild":
                options = [k for k in options if "catch_rate" not in ITEMS[k]]
            if not options:
                await _ephemeral(interaction, "Your bag has nothing usable here. Buy items with `/shop`.")
                return
            await _ephemeral(interaction, "Open your bag:", view=BagMenu(self, idx, options, interaction.user.id))
        elif kind == "run":
            await _ephemeral(interaction, "You try to run…")
            await self.submit(idx, be.Action("run"))

    async def submit(self, idx: int, action: be.Action) -> None:
        """Called by the menus once a player has picked an action."""
        if self.finished:
            return
        self.last_activity = time.time()
        if self.modes[idx] == "forced_switch":
            if action.kind == "switch" and action.slot is not None:
                self.last_log += self.engine.forced_switch(idx, action.slot)
                self.modes[idx] = "move"
            await self._advance()
            return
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

    def _status_line(self, idx: int) -> Optional[str]:
        p = self.participants[idx]
        if p.user_id is None:
            return None
        mode = self.modes[idx]
        if mode == "ready":
            return f"✅ **{p.name}** is ready"
        if mode == "forced_switch":
            return f"🔄 **{p.name}**, press **Pokémon** to send out your next Pokémon"
        return f"⏳ **{p.name}** is choosing… (press **Fight**)"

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
        status = [line for line in (self._status_line(0), self._status_line(1)) if line]
        if status:
            em.add_field(name="Waiting on", value="\n".join(status), inline=False)
        foe = self.engine.sides[1].active
        em.set_thumbnail(url=foe.individual.species.battle_sprite(foe.individual.shiny))
        em.set_footer(text="Your move menu is private: only you can see it.")
        return em

    async def _refresh(self) -> None:
        if self.message and not self.finished:
            try:
                await self.message.edit(embed=self._build_embed(), view=self.view)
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
                await self.message.edit(embed=embeds.battle(self.result), view=None)
            except discord.HTTPException:
                pass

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


async def start_trainer_battle(channel, challenger: BattleParticipant, opponent: BattleParticipant,
                               level: Optional[int] = None) -> BattleSession:
    session = BattleSession(channel, challenger, opponent, "trainer", level)
    await session.start()
    return session


async def start_wild_battle(channel, trainer_id, trainer_name, party, wild: classes.Individual) -> BattleSession:
    challenger = BattleParticipant(trainer_id, trainer_name, party)
    opponent = BattleParticipant(None, f"Wild {wild.species.name}", [wild])
    session = BattleSession(channel, challenger, opponent, "wild")
    await session.start()
    return session


async def forfeit(user_id: int) -> bool:
    session = USER_SESSIONS.get(user_id)
    if not session:
        return False
    return await session.forfeit(user_id)


class ChallengeView(discord.ui.View):
    """Sent when someone uses /battle: the opponent has to accept."""

    def __init__(self, challenger, opponent, level: Optional[int], battle_channel):
        super().__init__(timeout=120)
        self.challenger = challenger
        self.opponent = opponent
        self.level = level
        self.battle_channel = battle_channel
        self.message: Optional[discord.Message] = None
        self.done = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.opponent.id:
            return True
        if interaction.user.id == self.challenger.id:
            # The challenger may only cancel.
            return True
        await _ephemeral(interaction, "This challenge isn't for you.")
        return False

    @discord.ui.button(label="Accept", emoji="⚔️", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            await _ephemeral(interaction, "Only the challenged trainer can accept.")
            return
        if self.done:
            return
        for member in (self.challenger, self.opponent):
            users.register(member)
            if user_in_battle(member.id):
                await _ephemeral(interaction, f"{member.display_name} is already in a battle.")
                return
        a_party = users.get_party_members(self.challenger.id)
        b_party = users.get_party_members(self.opponent.id)
        if not a_party or not b_party:
            await _ephemeral(interaction, "Both trainers need a party. Use `/party add`.")
            return
        self.done = True
        self.stop()
        await interaction.response.edit_message(
            content=f"⚔️ {self.opponent.mention} accepted {self.challenger.mention}'s challenge!", view=None)
        session = await start_trainer_battle(
            self.battle_channel,
            BattleParticipant(self.challenger.id, self.challenger.display_name, a_party),
            BattleParticipant(self.opponent.id, self.opponent.display_name, b_party),
            self.level,
        )
        if self.battle_channel.id != interaction.channel_id and session.message:
            await interaction.followup.send(f"The battle is on in {session.message.jump_url}")

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.secondary)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.done:
            return
        self.done = True
        self.stop()
        who = "cancelled" if interaction.user.id == self.challenger.id else "declined"
        await interaction.response.edit_message(content=f"The challenge was {who}.", view=None)

    async def on_timeout(self) -> None:
        if not self.done and self.message:
            try:
                await self.message.edit(content="The challenge expired.", view=None)
            except discord.HTTPException:
                pass
