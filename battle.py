"""
Interactive Discord battles built on battle_engine, controlled with buttons.

The public battle message has Fight / Pokémon / Bag / Run / Forfeit buttons.
Pressing one opens a menu only you can see (so your opponent can't see
your choice). Recharge turns and two-turn moves are handled automatically.

Battles are saved after every turn (persist.py), so a restart doesn't end
them: the buttons on the battle message keep working. A battle nobody
touches for IDLE_TIMEOUT ends on its own.

The battle message shows a picture of the field (battle_render.py). If it
can't be drawn or Mew can't attach files there, the battle carries on as text.
The move menu has Mega Evolve / Z-Move / Terastallize toggles when they can
be used.

Modes:
  wild    - against a wild Pokémon (can catch / run)
  pvp     - between two players
  ranked  - between two players, all Pokémon at Lv50, rating changes (ranked.py)
  gym     - against a gym leader (gyms.py)
  elite4  - against the Elite Four / Champion (gyms.py)
Modules register FINISH_HOOKS[mode] to add rewards when a battle ends.
"""
from __future__ import annotations

import asyncio
import io
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence

import discord

from db import ITEMS

import battle_engine as be
import battle_render
import classes
import db
import dex
import economy
import embeds
import persist
import quests
import users
from views import ScopedView, ephemeral

BATTLE_ITEMS = ("potion", "superpotion", "hyperpotion", "fullheal", "pokeball", "greatball", "ultraball")
IDLE_TIMEOUT = 15 * 60
CHALLENGE_TIMEOUT = 120
KIND = "battle"
CHALLENGE_KIND = "challenge"
PVP_MODES = ("pvp", "ranked")
LEAGUE_MODES = ("gym", "elite4")

_SPRITE_MISSES: Dict[tuple, float] = {}  # sprites that failed to download recently: skip them for a while
SPRITE_RETRY = 600


async def _battle_sprite(species, shiny: bool) -> Optional[bytes]:
    import dex_view
    key = (species.id, shiny)
    if time.time() - _SPRITE_MISSES.get(key, 0) < SPRITE_RETRY:
        return None
    try:
        data = await asyncio.wait_for(dex_view.sprite(species, shiny), timeout=4)
    except asyncio.TimeoutError:
        data = None
    if data is None:
        _SPRITE_MISSES[key] = time.time()
    return data


# mode -> function(session) -> extra lines for the results (rewards etc.)
FINISH_HOOKS: Dict[str, Callable[["BattleSession"], List[str]]] = {}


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
    mode: str = "wild"
    notes: List[str] = field(default_factory=list)
    title: Optional[str] = None
    timed_out: bool = False


@dataclass
class Trainer:
    """Just enough of a discord.Member to rebuild a challenge after a restart."""
    id: int
    display_name: str
    bot: bool = False

    @property
    def mention(self) -> str:
        return f"<@{self.id}>"

    @property
    def name(self) -> str:
        return self.display_name


ACTIVE_SESSIONS: Dict[int, "BattleSession"] = {}
USER_SESSIONS: Dict[int, "BattleSession"] = {}


def user_in_battle(user_id: int) -> bool:
    session = USER_SESSIONS.get(user_id)
    if not session:
        return False
    if session.finished:
        session._unregister()
        return False
    return True


def session_for(user_id: int) -> Optional["BattleSession"]:
    return USER_SESSIONS.get(user_id) if user_in_battle(user_id) else None


# Engine callbacks live at module level so battles can be saved (pickled).
def _spend_item(uid: int, key: str) -> bool:
    return economy.user_spend_item(uid, key, 1)


def _item_lookup(key: str) -> dict:
    return ITEMS[key] if key in ITEMS else {"name": key}


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

class BattleView(ScopedView):
    """Buttons on the public battle message."""

    def __init__(self, session: "BattleSession"):
        super().__init__(timeout=None)
        self.session = session
        if session.battle_type != "wild":
            self.remove_item(self.run_button)

    @discord.ui.button(label="Fight", emoji="⚔️", style=discord.ButtonStyle.danger, custom_id="mew:battle:fight")
    async def fight_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.session.open_menu(interaction, "fight")

    @discord.ui.button(label="Pokémon", emoji="🔄", style=discord.ButtonStyle.primary, custom_id="mew:battle:switch")
    async def switch_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.session.open_menu(interaction, "switch")

    @discord.ui.button(label="Bag", emoji="🎒", style=discord.ButtonStyle.success, custom_id="mew:battle:bag")
    async def bag_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.session.open_menu(interaction, "bag")

    @discord.ui.button(label="Run", emoji="🏃", style=discord.ButtonStyle.secondary, custom_id="mew:battle:run")
    async def run_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.session.open_menu(interaction, "run")

    @discord.ui.button(label="Forfeit", emoji="🏳️", style=discord.ButtonStyle.secondary, custom_id="mew:battle:forfeit")
    async def forfeit_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.session.open_menu(interaction, "forfeit")


class ActionMenu(ScopedView):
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


GIMMICK_EMOJI = {"mega": "🧬", "z": "💠", "tera": "💎"}


class MoveMenu(ActionMenu):
    def __init__(self, session: "BattleSession", idx: int, gimmick: Optional[str] = None):
        super().__init__(session, idx)
        engine = session.engine
        mon = engine.sides[idx].active
        options = engine.gimmick_options(idx)
        self.gimmick = gimmick if gimmick in options else None
        usable = {m["id"] for m in engine.usable_moves(idx)}
        z_able = set(engine.z_moves(idx)) if self.gimmick == "z" else set()
        for move in mon.moves():
            pp = mon.pp.get(move["id"], 0)
            label = f"{move['name']} · {pp} PP"
            disabled = move["id"] not in usable
            if self.gimmick == "z":
                disabled = move["id"] not in z_able
                if not disabled:
                    label = f"{be.Z_MOVE_NAMES[move['type']]} ({be.z_power(move)})"
            button = discord.ui.Button(
                label=label[:80], row=0,
                emoji=dex.TYPE_EMOJI.get(move["type"]) or None,
                style=discord.ButtonStyle.primary if move["category"] != "Status" else discord.ButtonStyle.secondary,
                disabled=disabled,
            )
            button.callback = self._make(move)
            self.add_item(button)
        if not usable:
            struggle = discord.ui.Button(label="Struggle", style=discord.ButtonStyle.danger, row=0)
            struggle.callback = self._make(dex.get_move("struggle"))
            self.add_item(struggle)
        for kind in options:
            on = kind == self.gimmick
            label = be.GIMMICK_LABELS[kind] + (f": {mon.tera_type}" if kind == "tera" else "")
            toggle = discord.ui.Button(label=("✓ " if on else "") + label, emoji=GIMMICK_EMOJI[kind], row=1,
                                       style=discord.ButtonStyle.success if on else discord.ButtonStyle.secondary)
            toggle.callback = self._toggle(kind)
            self.add_item(toggle)

    def _toggle(self, kind: str):
        async def callback(interaction: discord.Interaction):
            if self.stale():
                await interaction.response.edit_message(
                    content="This menu is out of date. Use the buttons on the battle again.", embed=None, view=None)
                return
            new = None if self.gimmick == kind else kind
            await interaction.response.edit_message(view=MoveMenu(self.session, self.idx, new))
        return callback

    def _make(self, move: dict):
        async def callback(interaction: discord.Interaction):
            text = f"You chose **{move['name']}**."
            if self.gimmick == "z" and move["id"] != "struggle":
                text = f"💠 Z-Move: **{be.Z_MOVE_NAMES[move['type']]}**!"
            elif self.gimmick == "mega":
                text = f"🧬 Mega Evolution, then **{move['name']}**!"
            elif self.gimmick == "tera":
                text = f"💎 Terastallize, then **{move['name']}**!"
            await self.choose(interaction, be.Action("move", move_id=move["id"], gimmick=self.gimmick), text)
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
                 battle_type: str = "trainer", level: Optional[int] = None, mode: Optional[str] = None,
                 meta: Optional[dict] = None) -> None:
        self.channel = channel
        self.participants = (challenger, opponent)
        self.battle_type = battle_type
        self.level = level
        self.mode = mode or ("wild" if battle_type == "wild" else "pvp")
        self.meta = dict(meta or {})
        self.engine = be.BattleEngine(
            be.Side(challenger.name, challenger.user_id, challenger.party, level),
            be.Side(opponent.name, opponent.user_id, opponent.party, level),
            battle_type,
            spend_item=_spend_item,
            item_lookup=_item_lookup,
        )
        self.modes: List[str] = ["move", "move"]
        self.pending: Dict[int, be.Action] = {}
        self.last_log: List[str] = []
        self.message = None
        self.view: Optional[BattleView] = None
        self.finished = False
        self.result: Optional[BattleResult] = None
        self.last_activity = time.time()
        self.scope = db.current_scope()
        self.images = True

    def __repr__(self) -> str:
        names = " vs ".join(p.name for p in self.participants)
        return f"<BattleSession {self.mode}: {names}>"

    # -------------------------------------------------------------- saving
    @property
    def expires_at(self) -> float:
        return self.last_activity + IDLE_TIMEOUT

    def state(self) -> dict:
        return {
            "engine": self.engine, "participants": self.participants, "battle_type": self.battle_type,
            "level": self.level, "mode": self.mode, "meta": self.meta, "modes": self.modes,
            "pending": self.pending, "last_log": self.last_log, "last_activity": self.last_activity,
            "scope": self.scope,
        }

    def save(self) -> None:
        if self.message is not None and not self.finished:
            persist.save(KIND, self.message.id, getattr(self.channel, "id", None), self.state())

    @classmethod
    def from_state(cls, state: dict, channel, message) -> "BattleSession":
        session = cls.__new__(cls)
        session.channel = channel
        session.message = message
        session.engine = state["engine"]
        session.participants = tuple(state["participants"])
        session.battle_type = state["battle_type"]
        session.level = state["level"]
        session.mode = state["mode"]
        session.meta = state.get("meta", {})
        session.modes = state["modes"]
        session.pending = state["pending"]
        session.last_log = state["last_log"]
        session.last_activity = state["last_activity"]
        session.scope = state.get("scope", "")
        session.finished = False
        session.result = None
        session.images = True
        session.view = BattleView(session)
        return session

    def _register(self) -> None:
        if self.message is not None:
            ACTIVE_SESSIONS[self.message.id] = self
        for p in self.participants:
            if p.user_id is not None:
                USER_SESSIONS[p.user_id] = self
        persist.track(self)

    def _unregister(self) -> None:
        if self.message is not None:
            ACTIVE_SESSIONS.pop(self.message.id, None)
            persist.delete(KIND, self.message.id)
        if self.view:
            self.view.stop()
        persist.untrack(self)
        for p in self.participants:
            if p.user_id is not None and USER_SESSIONS.get(p.user_id) is self:
                USER_SESSIONS.pop(p.user_id, None)

    async def start(self):
        self.last_log = self.engine.start()
        self.view = BattleView(self)
        mentions = " ".join(f"<@{p.user_id}>" for p in self.participants if p.user_id is not None)
        picture = await self._picture()
        self.message = None
        if picture is not None:
            try:
                self.message = await self.channel.send(mentions, embed=self._build_embed(True), view=self.view,
                                                       file=picture)
            except discord.HTTPException:
                self.images = False  # no Attach Files permission here: play it as text
        if self.message is None:
            self.message = await self.channel.send(mentions, embed=self._build_embed(), view=self.view)
        self._register()
        await self._advance()
        return self.message

    def _side_for(self, user_id: int) -> Optional[int]:
        for idx, p in enumerate(self.participants):
            if p.user_id == user_id:
                return idx
        return None

    # --------------------------------------------------------------- input
    async def open_menu(self, interaction: discord.Interaction, kind: str) -> None:
        idx = self._side_for(interaction.user.id)
        if idx is None:
            await ephemeral(interaction, "This isn't your battle! Start your own with `/battle`.")
            return
        if self.finished:
            await ephemeral(interaction, "This battle is over.")
            return
        self.last_activity = time.time()
        side = self.engine.sides[idx]
        mode = self.modes[idx]
        if kind == "forfeit":
            await ephemeral(interaction, "Are you sure you want to forfeit?", view=ConfirmForfeit(self, idx))
            return
        if mode == "ready":
            await ephemeral(interaction, "You've already chosen. Waiting for the other trainer…")
            return
        if mode == "forced_switch" or kind == "switch":
            if not any(side.can_switch_to(i) for i in range(len(side.mons))):
                await ephemeral(interaction, "You have no other Pokémon that can battle!")
                return
            prompt = "Choose your next Pokémon:" if mode == "forced_switch" else "Switch to which Pokémon?"
            await ephemeral(interaction, prompt, view=PartyMenu(self, idx))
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
            if mon.choice_lock and mon.held in be.CHOICE_ITEMS:
                lines.append(f"*Locked into {dex.get_move(mon.choice_lock)['name']} by its {_item_lookup(mon.held)['name']}.*")
            elif mon.held == "assaultvest":
                lines.append("*Its Assault Vest prevents status moves.*")
            options = self.engine.gimmick_options(idx)
            if options:
                hints = {"mega": f"🧬 Can **Mega Evolve** ({_item_lookup(mon.item)['name']})",
                         "z": f"💠 Can use a **Z-Move** ({_item_lookup(mon.item)['name']})",
                         "tera": f"💎 Can **Terastallize** into the {mon.tera_type} type"}
                lines.append("")
                lines += [hints[k] for k in options]
                lines.append("*Turn one on with the buttons below, then pick a move. Each works once per battle.*")
            embed = discord.Embed(title=f"What will {mon.name} do?", description="\n".join(lines), color=0xE12005)
            await ephemeral(interaction, embed=embed, view=MoveMenu(self, idx))
        elif kind == "bag":
            options = [k for k in BATTLE_ITEMS if k in ITEMS and _item_count(interaction.user.id, k) > 0]
            if self.battle_type != "wild":
                options = [k for k in options if "catch_rate" not in ITEMS[k]]
            if self.mode == "ranked":
                options = []
            if not options:
                text = "Items from the bag aren't allowed in ranked battles." if self.mode == "ranked" else \
                    "Your bag has nothing usable here. Buy items with `/shop`."
                await ephemeral(interaction, text)
                return
            await ephemeral(interaction, "Open your bag:", view=BagMenu(self, idx, options, interaction.user.id))
        elif kind == "run":
            await ephemeral(interaction, "You try to run…")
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
            self.save()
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

    async def expire(self) -> None:
        """Nobody pressed anything for IDLE_TIMEOUT: whoever we're waiting on loses."""
        if self.finished:
            return
        waiting = [i for i, p in enumerate(self.participants) if p.user_id is not None and self.modes[i] != "ready"]
        self.engine.finished = True
        if self.battle_type == "wild":
            self.engine.fled = True
            self.engine.winner = None
        elif len(waiting) == 1:
            self.engine.winner = 1 - waiting[0]
        else:
            self.engine.winner = None
        await self._conclude(timed_out=True)

    # ---------------------------------------------------------------- output
    def _side_text(self, idx: int) -> str:
        side = self.engine.sides[idx]
        mon = side.active
        status = f" `{mon.status_tag()}`" if mon.status else ""
        boosts = " ".join(f"{be.BOOST_NAMES[s]} {v:+d}" for s, v in mon.boosts.items() if v)
        party = "".join("🔴" if m.fainted else "🟢" for m in side.mons)
        ability = mon.ability
        if mon.item:
            ability += f" · @ {_item_lookup(mon.item)['name']}"
        lines = [
            f"**{mon.display()}**{status}",
            f"{dex.type_badge(mon.types)} · {ability}",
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

    def title(self) -> str:
        if self.meta.get("title"):
            return self.meta["title"]
        return {"wild": "🌿 Wild Battle", "ranked": "🏆 Ranked Battle", "gym": "🏟️ Gym Battle",
                "elite4": "👑 Pokémon League"}.get(self.mode, "⚔️ Trainer Battle")

    WEATHER_NAMES = {"sun": "Harsh sunlight", "rain": "Rain", "sand": "Sandstorm", "snow": "Snow"}

    async def _picture(self) -> Optional[discord.File]:
        """The battle scene as an image, or None if it can't be drawn."""
        if not getattr(self, "images", True):
            return None
        try:
            sides = self.engine.sides
            sprites = [await _battle_sprite(s.active.species, s.active.individual.shiny) for s in sides]
            infos = [battle_render.mon_info(s.active, [not m.fainted for m in s.mons]) for s in sides]
            caption = f"Turn {self.engine.turn}"
            if self.engine.weather:
                caption += f" · {self.WEATHER_NAMES.get(self.engine.weather, '')}"
            png = await asyncio.to_thread(battle_render.render, infos, sprites, self.engine.weather, self.mode, caption)
        except Exception as error:  # drawing must never break a battle
            print(f"Couldn't draw the battle: {error!r}")
            return None
        return discord.File(io.BytesIO(png), filename="battle.png")

    def _build_embed(self, picture: bool = False) -> discord.Embed:
        title = self.title()
        if self.level:
            title += f" (all Pokémon at Lv{self.level})"
        color = {"wild": 0x3BA55C, "ranked": 0xF1C40F, "gym": 0xE67E22, "elite4": 0x9B59B6}.get(self.mode, 0x5B6EE1)
        em = discord.Embed(title=title, color=color)
        weather = {"sun": "☀️ Harsh sunlight", "rain": "🌧️ Rain", "sand": "🌪️ Sandstorm", "snow": "🌨️ Snow"}
        desc = f"Turn {self.engine.turn}"
        if self.engine.weather:
            desc += f" · {weather[self.engine.weather]}"
        if self.meta.get("intro") and self.engine.turn == 1:
            desc = f"*{self.meta['intro']}*\n" + desc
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
        if picture:
            em.set_image(url="attachment://battle.png")
        else:
            em.set_thumbnail(url=foe.species.battle_sprite(foe.individual.shiny))
        em.set_footer(text="Your move menu is private: only you can see it.")
        return em

    async def _refresh(self) -> None:
        if self.message is None or self.finished:
            return
        picture = await self._picture()
        if picture is not None:
            try:
                await self.message.edit(embed=self._build_embed(True), view=self.view, attachments=[picture])
                return
            except discord.HTTPException:
                self.images = False  # e.g. no Attach Files permission here: carry on as text
        try:
            await self.message.edit(embed=self._build_embed(), view=self.view, attachments=[])
        except discord.HTTPException:
            pass

    # ------------------------------------------------------------- endings
    async def _conclude(self, forfeited_by: Optional[str] = None, timed_out: bool = False) -> None:
        if self.finished:
            return
        self.finished = True
        engine = self.engine
        rewards = self._distribute_bp()
        consumed = self._consumed_items()
        exp_log = self._award_experience(consumed)
        caught = None
        if engine.caught is not None:
            catcher = self.participants[engine.winner]
            caught = engine.caught
            wild_mon = self.engine.sides[1 - engine.winner].active
            if wild_mon.consumed_item and caught.held_item == wild_mon.consumed_item:
                caught.held_item = None
            caught.mark_caught(engine.caught_ball or "pokeball")
            users.catch_pokemon(catcher.user_id, caught)
        self._record_dex()
        self._record_battles()
        notes = self._record_quests()
        hook = FINISH_HOOKS.get(self.mode)
        if hook is not None:
            try:
                notes = hook(self) + notes
            except Exception as error:  # rewards must never break the end of a battle
                print(f"Battle finish hook for {self.mode} failed: {error!r}")
        if timed_out:
            notes.insert(0, "⌛ The battle timed out because nobody made a move.")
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
            mode=self.mode,
            notes=notes,
            title=self.title(),
            timed_out=timed_out,
        )
        self._unregister()
        if self.message is not None:
            try:
                await self.message.edit(embed=embeds.battle(self.result), view=None, attachments=[])
            except discord.HTTPException:
                pass

    def _distribute_bp(self) -> Dict[int, int]:
        engine = self.engine
        a, b = self.participants
        rewards: Dict[int, int] = {}
        if engine.caught is not None or engine.fled or self.mode in LEAGUE_MODES:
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

    def _consumed_items(self) -> Dict[int, Dict[str, str]]:
        """Items used up per player. Battles between players give everything back, like link battles."""
        out: Dict[int, Dict[str, str]] = {}
        if self.mode in PVP_MODES:
            return out
        for side in self.engine.sides:
            if side.user_id is None:
                continue
            used = {m.individual.instance_id: m.consumed_item for m in side.mons if m.consumed_item}
            if used:
                out[side.user_id] = used
        return out

    def _award_experience(self, consumed: Dict[int, Dict[str, str]]) -> Dict[int, List[str]]:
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
            evolved = 0
            for mon in side.mons:
                if mon.participated:
                    mon.individual.friendship = min(classes.MAX_FRIENDSHIP, mon.individual.friendship + 1)
                exp = gained.get(id(mon), 0)
                if exp:
                    result = mon.individual.gain_experience(exp)
                    events.append(f"{mon.individual.get_name()} gained {exp} Exp.")
                    evolved += len(result["evolution"])
                    for msg in result["level"] + result["evolution"] + result["moves"]:
                        events.append(f"{mon.individual.get_name()} {msg}" if not msg[0].isupper() else msg)
            users.save_battle_party(uid, [m.individual for m in side.mons], consumed.get(uid))
            for mon in side.mons:
                users.mark_caught_species(uid, mon.individual.species)
            if evolved:
                quests.record(uid, "evolve", evolved)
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
            context = {"type": self.battle_type, "mode": self.mode}
            if self.battle_type == "trainer" and other.user_id:
                context["opponent"] = other.user_id
            elif self.battle_type == "trainer":
                context["opponent_name"] = other.name
            elif other.party:
                wild = other.party[0]
                context.update({"pokemon": wild.species.pokedex_number, "name": wild.species.name})
            if engine.caught is not None:
                outcome = "catch"
            users.record_battle(p.user_id, outcome, context)

    def _record_quests(self) -> List[str]:
        notes: List[str] = []
        engine = self.engine
        for idx, p in enumerate(self.participants):
            if p.user_id is None:
                continue
            done = quests.record(p.user_id, "battle")
            if engine.winner == idx and not engine.fled and engine.caught is None:
                if self.mode == "wild":
                    done += quests.record(p.user_id, "win_wild")
                else:
                    done += quests.record(p.user_id, "win_trainer")
                    if self.mode in LEAGUE_MODES:
                        done += quests.record(p.user_id, "win_gym")
            notes += [f"🎯 {p.name} completed a quest: {q}" for q in done]
        return notes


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
                               level: Optional[int] = None, mode: str = "pvp",
                               meta: Optional[dict] = None) -> BattleSession:
    session = BattleSession(channel, challenger, opponent, "trainer", level, mode=mode, meta=meta)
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


@persist.restorer(KIND)
async def _restore_battle(client, message_id: int, channel_id: Optional[int], state: dict) -> None:
    channel = client.get_partial_messageable(channel_id)
    session = BattleSession.from_state(state, channel, channel.get_partial_message(message_id))
    client.add_view(session.view, message_id=message_id)
    session._register()


# ---------------------------------------------------------------------------
# Challenges
# ---------------------------------------------------------------------------

class ChallengeView(ScopedView):
    """Sent when someone uses /battle: the opponent has to accept."""

    def __init__(self, challenger, opponent, level: Optional[int], battle_channel, ranked: bool = False,
                 expires_at: Optional[float] = None, scope: Optional[str] = None):
        super().__init__(timeout=None)
        self.challenger = challenger
        self.opponent = opponent
        self.level = level
        self.ranked = ranked
        self.battle_channel = battle_channel
        self.message = None
        self.done = False
        self.expires_at = expires_at or time.time() + CHALLENGE_TIMEOUT
        self.scope = db.current_scope() if scope is None else scope

    def state(self) -> dict:
        return {
            "challenger": (self.challenger.id, self.challenger.display_name),
            "opponent": (self.opponent.id, self.opponent.display_name),
            "level": self.level, "ranked": self.ranked, "expires_at": self.expires_at, "scope": self.scope,
            "battle_channel": getattr(self.battle_channel, "id", None),
        }

    def attach(self, message) -> None:
        self.message = message
        persist.track(self)
        persist.save(CHALLENGE_KIND, message.id, getattr(message.channel, "id", None), self.state())

    def _finish(self) -> None:
        self.done = True
        self.stop()
        persist.untrack(self)
        if self.message is not None:
            persist.delete(CHALLENGE_KIND, self.message.id)

    async def check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id in (self.opponent.id, self.challenger.id):
            return True  # the challenger may only cancel
        await ephemeral(interaction, "This challenge isn't for you.")
        return False

    @discord.ui.button(label="Accept", emoji="⚔️", style=discord.ButtonStyle.success, custom_id="mew:challenge:accept")
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            await ephemeral(interaction, "Only the challenged trainer can accept.")
            return
        if self.done:
            await ephemeral(interaction, "This challenge is no longer open.")
            return
        for member in (self.challenger, self.opponent):
            users.register(member)
            if user_in_battle(member.id):
                await ephemeral(interaction, f"{member.display_name} is already in a battle.")
                return
        a_party = users.get_party_members(self.challenger.id)
        b_party = users.get_party_members(self.opponent.id)
        if not a_party or not b_party:
            await ephemeral(interaction, "Both trainers need a party. Use `/party add`.")
            return
        self._finish()
        kind = "ranked " if self.ranked else ""
        await interaction.response.edit_message(
            content=f"⚔️ {self.opponent.mention} accepted {self.challenger.mention}'s {kind}challenge!", view=None)
        session = await start_trainer_battle(
            self.battle_channel,
            BattleParticipant(self.challenger.id, self.challenger.display_name, a_party),
            BattleParticipant(self.opponent.id, self.opponent.display_name, b_party),
            self.level,
            mode="ranked" if self.ranked else "pvp",
        )
        if getattr(self.battle_channel, "id", None) != interaction.channel_id and session.message is not None:
            await interaction.followup.send(f"The battle is on in {session.message.jump_url}")

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.secondary, custom_id="mew:challenge:decline")
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.done:
            await ephemeral(interaction, "This challenge is no longer open.")
            return
        self._finish()
        who = "cancelled" if interaction.user.id == self.challenger.id else "declined"
        await interaction.response.edit_message(content=f"The challenge was {who}.", view=None)

    async def expire(self) -> None:
        if self.done:
            return
        self._finish()
        if self.message is not None:
            try:
                await self.message.edit(content="The challenge expired.", view=None)
            except discord.HTTPException:
                pass


@persist.restorer(CHALLENGE_KIND)
async def _restore_challenge(client, message_id: int, channel_id: Optional[int], state: dict) -> None:
    challenger = Trainer(*state["challenger"])
    opponent = Trainer(*state["opponent"])
    arena = client.get_partial_messageable(state.get("battle_channel") or channel_id)
    view = ChallengeView(challenger, opponent, state.get("level"), arena, state.get("ranked", False),
                         expires_at=state.get("expires_at"), scope=state.get("scope", ""))
    view.message = client.get_partial_messageable(channel_id).get_partial_message(message_id)
    client.add_view(view, message_id=message_id)
    persist.track(view)
