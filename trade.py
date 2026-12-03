"""
Trading between players.

/trade partner:@someone [pokemon] [bp] posts a trade window. Each trader sets
their offer (a Pokémon and/or BP) with the Offer button, then both press
Confirm. Changing an offer clears both confirmations, so nobody can swap
something out at the last second. The window closes after TRADE_TIMEOUT.

Pokémon that evolve by trading (Kadabra, Haunter, Onix holding a Metal
Coat, Karrablast for Shelmet...) evolve when the trade goes through.
"""
from __future__ import annotations

import time
from typing import Dict, List, Optional, Tuple

import discord

from db import ITEMS

import battle
import classes
import db
import persist
import quests
import users
from db import USERS
from views import ScopedModal, ScopedView, ephemeral

KIND = "trade"
TRADE_TIMEOUT = 15 * 60
MAX_BP = 1_000_000


def find_mon(uid: int, query: str) -> Tuple[Optional[int], Optional[classes.Individual], str]:
    """Resolve '3', 'Pikachu' or a nickname to (1-based index, Pokémon, error)."""
    query = (query or "").strip()
    roster = users.ensure_user_record(uid).get("pokemon", [])
    if not query:
        return None, None, ""
    if query.lstrip("#").isdigit():
        idx = int(query.lstrip("#"))
        if 1 <= idx <= len(roster):
            return idx, classes.Individual.from_dict(roster[idx - 1]), ""
        return None, None, f"You don't have a Pokémon #{idx}. Check `/box`."
    q = query.lower()
    for exact in (True, False):
        for idx, data in enumerate(roster, start=1):
            mon = classes.Individual.from_dict(data)
            if not mon:
                continue
            names = [mon.species.name.lower(), (mon.nickname or "").lower()]
            if any((n == q) if exact else (q in n) for n in names if n):
                return idx, mon, ""
    return None, None, f"I couldn't find \"{query}\" in your collection. Use its number from `/box`."


def _locate(uid: int, instance_id: str) -> Tuple[Optional[int], Optional[classes.Individual]]:
    for pos, data in enumerate(users.ensure_user_record(uid).get("pokemon", [])):
        if data.get("uid") == instance_id:
            return pos, classes.Individual.from_dict(data)
    return None, None


class TradeSession(ScopedView):
    def __init__(self, a, b, expires_at: Optional[float] = None, scope: Optional[str] = None):
        super().__init__(timeout=None)
        self.traders = (a, b)  # objects with .id / .display_name / .mention
        self.offers: Dict[int, dict] = {a.id: {"mon": None, "bp": 0}, b.id: {"mon": None, "bp": 0}}
        self.confirmed: set = set()
        self.done = False
        self.message = None
        self.expires_at = expires_at or time.time() + TRADE_TIMEOUT
        self.scope = db.current_scope() if scope is None else scope

    # -------------------------------------------------------------- saving
    def state(self) -> dict:
        return {"a": (self.traders[0].id, self.traders[0].display_name),
                "b": (self.traders[1].id, self.traders[1].display_name),
                "offers": self.offers, "confirmed": list(self.confirmed),
                "expires_at": self.expires_at, "scope": self.scope}

    def save(self) -> None:
        if self.message is not None and not self.done:
            persist.save(KIND, self.message.id, getattr(self.message.channel, "id", None), self.state())

    def attach(self, message) -> None:
        self.message = message
        persist.track(self)
        self.save()

    def _finish(self) -> None:
        self.done = True
        self.stop()
        persist.untrack(self)
        if self.message is not None:
            persist.delete(KIND, self.message.id)

    # ------------------------------------------------------------- offers
    def other(self, uid: int):
        return self.traders[1] if self.traders[0].id == uid else self.traders[0]

    def set_offer(self, uid: int, mon: Optional[classes.Individual], bp: int) -> None:
        self.offers[uid] = {"mon": mon.instance_id if mon else None, "bp": max(0, int(bp))}
        self.confirmed.clear()
        self.save()

    def offer_text(self, uid: int) -> str:
        offer = self.offers[uid]
        lines = []
        if offer["mon"]:
            _, mon = _locate(uid, offer["mon"])
            if mon:
                item = f" @ {ITEMS[mon.held_item]['name']}" if mon.held_item and mon.held_item in ITEMS else ""
                lines.append(f"**{mon.display()}**{item}\n{mon.nature} · {mon.ability} · IVs {mon.iv_percent():.0f}%")
            else:
                lines.append("*(that Pokémon is gone)*")
        if offer["bp"]:
            lines.append(f"🪙 {offer['bp']} BP")
        return "\n".join(lines) or "*Nothing yet: press **Offer**.*"

    def embed(self, note: str = "") -> discord.Embed:
        a, b = self.traders
        em = discord.Embed(title=f"🔁 Trade: {a.display_name} ⇄ {b.display_name}", color=0x1ABC9C)
        em.description = note or "Both trainers set an offer with **Offer**, then press **Confirm**."
        for trader in self.traders:
            tick = " ✅" if trader.id in self.confirmed else ""
            em.add_field(name=f"{trader.display_name} offers{tick}", value=self.offer_text(trader.id), inline=True)
        left = max(0, int(self.expires_at - time.time()))
        em.set_footer(text=f"Changing an offer clears both confirmations · closes in {left // 60} min")
        return em

    async def refresh(self, interaction: discord.Interaction, note: str = "") -> None:
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=self.embed(note), view=self)
        else:
            await interaction.response.edit_message(embed=self.embed(note), view=self)

    # ------------------------------------------------------------- buttons
    async def check(self, interaction: discord.Interaction) -> bool:
        if self.done:
            await ephemeral(interaction, "This trade is closed.")
            return False
        if interaction.user.id not in self.offers:
            await ephemeral(interaction, "This trade isn't yours. Start one with `/trade`.")
            return False
        return True

    @discord.ui.button(label="Offer", emoji="📦", style=discord.ButtonStyle.primary, custom_id="mew:trade:offer")
    async def offer_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(OfferModal(self, interaction.user.id))

    @discord.ui.button(label="Confirm", emoji="✅", style=discord.ButtonStyle.success, custom_id="mew:trade:confirm")
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if not any(o["mon"] or o["bp"] for o in self.offers.values()):
            await ephemeral(interaction, "Nobody has offered anything yet.")
            return
        if uid in self.confirmed:
            self.confirmed.discard(uid)
            self.save()
            await self.refresh(interaction, f"{interaction.user.display_name} un-confirmed.")
            return
        self.confirmed.add(uid)
        if len(self.confirmed) < 2:
            self.save()
            await self.refresh(interaction, f"✅ {interaction.user.display_name} confirmed. Waiting for "
                                            f"{self.other(uid).display_name}…")
            return
        ok, text, lines = self.execute()
        if not ok:
            self.confirmed.clear()
            self.save()
            await self.refresh(interaction, f"❌ {text}")
            return
        self._finish()
        em = self.embed()
        em.title = "🔁 Trade complete!"
        em.description = "\n".join(lines)
        em.color = 0x2ECC71
        em.set_footer(text="Thanks for trading!")
        await interaction.response.edit_message(embed=em, view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, custom_id="mew:trade:cancel")
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self._finish()
        em = self.embed()
        em.title = "🔁 Trade cancelled"
        em.description = f"{interaction.user.display_name} cancelled the trade."
        em.color = 0x99AAB5
        await interaction.response.edit_message(embed=em, view=None)

    # ------------------------------------------------------------- execute
    def execute(self) -> Tuple[bool, str, List[str]]:
        a, b = self.traders
        for trader in self.traders:
            if battle.user_in_battle(trader.id):
                return False, f"{trader.display_name} is in a battle. Finish it first.", []
        found: Dict[int, Tuple[Optional[int], Optional[classes.Individual]]] = {}
        for trader in self.traders:
            offer = self.offers[trader.id]
            pos, mon = (None, None)
            if offer["mon"]:
                pos, mon = _locate(trader.id, offer["mon"])
                if mon is None:
                    return False, f"{trader.display_name} no longer has the Pokémon they offered.", []
            if users.ensure_user_record(trader.id).get("bp", 0) < offer["bp"]:
                return False, f"{trader.display_name} doesn't have {offer['bp']} BP anymore.", []
            found[trader.id] = (pos, mon)
        for trader in self.traders:
            roster = users.ensure_user_record(trader.id)["pokemon"]
            giving = 1 if found[trader.id][1] else 0
            getting = 1 if found[self.other(trader.id).id][1] else 0
            if len(roster) - giving + getting < 1:
                return False, f"{trader.display_name} can't trade away their last Pokémon.", []

        # Take everything first, then hand it over.
        lines: List[str] = []
        for trader in self.traders:
            mon = found[trader.id][1]
            user = users.ensure_user_record(trader.id)
            if mon:
                user["pokemon"] = [p for p in user["pokemon"] if p.get("uid") != mon.instance_id]
                user["party"] = [p for p in user["party"] if p != mon.instance_id]
            user["bp"] = user.get("bp", 0) - self.offers[trader.id]["bp"]
            USERS[trader.id] = user
            USERS.save_item(trader.id)
        original_species = {uid: (mon.species if mon else None) for uid, (_, mon) in found.items()}
        for trader in self.traders:
            receiver = self.other(trader.id)
            mon = found[trader.id][1]
            bp = self.offers[trader.id]["bp"]
            if bp:
                users.adjust_bp(receiver.id, bp)
                lines.append(f"🪙 {receiver.display_name} received {bp} BP.")
            if mon:
                mon.friendship = mon.species.base_friendship
                evo = mon.trade_evolution(original_species[receiver.id])
                text = f"📦 {receiver.display_name} received **{mon.display()}**!"
                if evo:
                    old = mon.species.name
                    needed = evo.data.get("evoItem")
                    mon.evolve(evo)
                    if needed:
                        mon.held_item = None
                    events = {"moves": []}
                    mon._learn_level_moves(0, 0, events, evolved=True)
                    text += f"\n✨ What? {old} is evolving! It evolved into **{evo.name}**!"
                users.catch_pokemon(receiver.id, mon, None, count_quest=False)
                lines.append(text)
        for trader in self.traders:
            done = quests.record(trader.id, "trade")
            lines += [f"🎯 {trader.display_name} completed a quest: {q}" for q in done]
            user = users.ensure_user_record(trader.id)
            user.setdefault("stats", {})["trades"] = user.get("stats", {}).get("trades", 0) + 1
            USERS[trader.id] = user
            USERS.save_item(trader.id)
        return True, "", lines or ["Nothing changed hands."]

    async def expire(self) -> None:
        if self.done:
            return
        self._finish()
        if self.message is not None:
            em = self.embed()
            em.title = "🔁 Trade expired"
            em.description = "Nobody finished the trade in time."
            em.color = 0x99AAB5
            try:
                await self.message.edit(embed=em, view=None)
            except discord.HTTPException:
                pass


class OfferModal(ScopedModal):
    def __init__(self, session: TradeSession, uid: int):
        super().__init__(title="Your offer")
        self.session = session
        self.uid = uid
        current = session.offers.get(uid, {})
        default_mon = ""
        if current.get("mon"):
            pos, _ = _locate(uid, current["mon"])
            default_mon = str(pos + 1) if pos is not None else ""
        self.pokemon = discord.ui.TextInput(label="Pokémon (number from /box, or its name)", required=False,
                                            max_length=40, default=default_mon or None,
                                            placeholder="e.g. 3 or Pikachu (leave empty for none)")
        self.bp = discord.ui.TextInput(label="BP to add (optional)", required=False, max_length=9,
                                       default=str(current.get("bp") or "") or None, placeholder="0")
        self.add_item(self.pokemon)
        self.add_item(self.bp)

    async def on_submit(self, interaction: discord.Interaction):
        session = self.session
        if session.done:
            await ephemeral(interaction, "This trade is closed.")
            return
        raw_bp = (self.bp.value or "0").replace(",", "").strip() or "0"
        if not raw_bp.isdigit() or int(raw_bp) > MAX_BP:
            await ephemeral(interaction, "BP must be a whole number.")
            return
        bp = int(raw_bp)
        if bp > users.ensure_user_record(self.uid).get("bp", 0):
            await ephemeral(interaction, f"You only have {users.ensure_user_record(self.uid).get('bp', 0)} BP.")
            return
        mon = None
        if self.pokemon.value and self.pokemon.value.strip():
            _, mon, err = find_mon(self.uid, self.pokemon.value)
            if err:
                await ephemeral(interaction, err)
                return
        session.set_offer(self.uid, mon, bp)
        await session.refresh(interaction, f"📦 {interaction.user.display_name} updated their offer.")


async def start(interaction: discord.Interaction, partner, pokemon: Optional[int], bp: int) -> Optional[str]:
    """Open a trade window. Returns an error message, or None on success."""
    me = interaction.user
    if partner.id == me.id:
        return "You can't trade with yourself!"
    if getattr(partner, "bot", False):
        return "Bots can't trade."
    users.register(partner)
    for trader in (me, partner):
        if battle.user_in_battle(trader.id):
            return f"{trader.display_name} is in a battle right now."
    mon = None
    if pokemon:
        _, mon = users.get_collection_mon(me.id, pokemon)
        if mon is None:
            return "I couldn't find that Pokémon in your collection."
    if bp and bp > users.ensure_user_record(me.id).get("bp", 0):
        return "You don't have that much BP."
    session = TradeSession(me, partner)
    if mon or bp:
        session.offers[me.id] = {"mon": mon.instance_id if mon else None, "bp": bp or 0}
    await interaction.response.send_message(
        f"{partner.mention}, **{me.display_name}** wants to trade with you!", embed=session.embed(), view=session,
        allowed_mentions=discord.AllowedMentions(users=[partner]))
    session.attach(await interaction.original_response())
    return None


@persist.restorer(KIND)
async def _restore(client, message_id: int, channel_id: Optional[int], state: dict) -> None:
    a, b = battle.Trainer(*state["a"]), battle.Trainer(*state["b"])
    session = TradeSession(a, b, expires_at=state.get("expires_at"), scope=state.get("scope", ""))
    session.offers = {int(k): v for k, v in state["offers"].items()}
    session.confirmed = set(state.get("confirmed", []))
    session.message = client.get_partial_messageable(channel_id).get_partial_message(message_id)
    client.add_view(session, message_id=message_id)
    persist.track(session)
