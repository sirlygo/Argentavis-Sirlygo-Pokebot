"""
The auction house.

/auction sell puts a Pokémon or items up for auction in the server's auction
channel. The lot is taken from the seller straight away and held by Mew, and
every bid's BP is held too (an outbid trainer gets theirs back at once), so
nothing can be spent twice.

- Bid: at least the starting bid, then at least MIN_RAISE more than the top bid.
  A bid in the last ANTI_SNIPE seconds pushes the end back.
- Buy Now (optional): ends the auction immediately at that price.
- Cancel: the seller can take the lot back while nobody has bid.
- When time runs out the top bidder gets the lot and the seller gets the BP
  minus a FEE; with no bids the lot goes back to the seller.

Listings are saved (persist.py), so a restart doesn't lose them.
"""
from __future__ import annotations

import math
import time
from typing import List, Optional, Tuple

import discord

import battle
import classes
import db
import economy
import embeds
import guild_config
import persist
import users
from db import ITEMS, USERS
from views import ScopedModal, ScopedView, ephemeral

KIND = "auction"
DURATIONS = {1: "1 hour", 6: "6 hours", 12: "12 hours", 24: "1 day", 48: "2 days"}
FEE = 0.05
MIN_RAISE = 0.05
ANTI_SNIPE = 120
MAX_LISTINGS = 5
MAX_BP = 10_000_000


def min_next_bid(listing: "Listing") -> int:
    if listing.bidder is None:
        return listing.start_bid
    return listing.bid + max(1, math.ceil(listing.bid * MIN_RAISE))


def fee_for(amount: int) -> int:
    return int(amount * FEE)


class Listing(ScopedView):
    def __init__(self, seller, lot: dict, start_bid: int, buy_now: Optional[int], hours: int,
                 expires_at: Optional[float] = None, scope: Optional[str] = None):
        super().__init__(timeout=None)
        self.seller = battle.Trainer(seller.id, seller.display_name)
        self.lot = lot  # {"kind": "pokemon", "data": {...}} or {"kind": "item", "key": ..., "qty": n}
        self.start_bid = start_bid
        self.buy_now = buy_now
        self.hours = hours
        self.bid = 0
        self.bidder: Optional[battle.Trainer] = None
        self.bids = 0
        self.expires_at = expires_at or time.time() + hours * 3600
        self.scope = db.current_scope() if scope is None else scope
        self.message = None
        self.done = False
        if not buy_now:
            self.remove_item(self.buy_button)

    # -------------------------------------------------------------- saving
    def state(self) -> dict:
        return {"seller": (self.seller.id, self.seller.display_name), "lot": self.lot,
                "start_bid": self.start_bid, "buy_now": self.buy_now, "hours": self.hours, "bid": self.bid,
                "bidder": (self.bidder.id, self.bidder.display_name) if self.bidder else None,
                "bids": self.bids, "expires_at": self.expires_at, "scope": self.scope}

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

    # ---------------------------------------------------------------- lot
    def mon(self) -> Optional[classes.Individual]:
        return classes.Individual.from_dict(self.lot["data"]) if self.lot["kind"] == "pokemon" else None

    def lot_name(self) -> str:
        if self.lot["kind"] == "pokemon":
            mon = self.mon()
            return mon.display() if mon else "a Pokémon"
        item = ITEMS[self.lot["key"]]["name"] if self.lot["key"] in ITEMS else self.lot["key"]
        return f"{item} ×{self.lot['qty']}" if self.lot["qty"] > 1 else item

    def _deliver(self, uid: int) -> None:
        """Hand the lot to a player (the winner, or the seller if it didn't sell)."""
        if self.lot["kind"] == "pokemon":
            mon = self.mon()
            if mon is not None:
                users.catch_pokemon(uid, mon, None, count_quest=False)
        else:
            economy.user_gain_item(uid, self.lot["key"], self.lot["qty"])

    # --------------------------------------------------------------- embed
    def embed(self, note: str = "") -> discord.Embed:
        em = discord.Embed(title=f"💰 Auction: {self.lot_name()}"[:256], color=0xE5A50A)
        lines = []
        mon = self.mon()
        if mon is not None:
            item = f" · @ {ITEMS[mon.held_item]['name']}" if mon.held_item and mon.held_item in ITEMS else ""
            lines.append(f"{mon.nature} · {mon.ability} · IVs {mon.iv_percent():.0f}% · Tera {mon.tera_type}{item}")
            em.set_thumbnail(url=mon.species.battle_sprite(mon.shiny))
        elif self.lot["key"] in ITEMS:
            lines.append(f"*{ITEMS[self.lot['key']].get('description', '')}*")
        if note:
            lines.insert(0, note)
        em.description = "\n".join(lines)
        em.add_field(name="Seller", value=self.seller.display_name)
        if self.bidder:
            em.add_field(name="Top bid", value=f"🪙 {self.bid:,} BP by **{self.bidder.display_name}**")
        else:
            em.add_field(name="Starting bid", value=f"🪙 {self.start_bid:,} BP")
        if self.buy_now:
            em.add_field(name="Buy now", value=f"🪙 {self.buy_now:,} BP")
        em.add_field(name="Ends", value=f"<t:{int(self.expires_at)}:R>")
        em.add_field(name="Bids", value=str(self.bids))
        if not self.done:
            em.set_footer(text=f"Next bid at least {min_next_bid(self):,} BP · bids near the end add "
                               f"{ANTI_SNIPE // 60} min · {int(FEE * 100)}% fee for the seller")
        return em

    async def refresh(self, interaction: discord.Interaction, note: str = "") -> None:
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=self.embed(note), view=self)
        else:
            await interaction.response.edit_message(embed=self.embed(note), view=self)

    # ------------------------------------------------------------- actions
    def place_bid(self, bidder, amount: int, now: Optional[float] = None) -> Tuple[bool, str]:
        now = now or time.time()
        if self.done or now >= self.expires_at:
            return False, "This auction has ended."
        if bidder.id == self.seller.id:
            return False, "You can't bid on your own auction."
        if self.bidder is not None and bidder.id == self.bidder.id:
            return False, "You're already the top bidder."
        if amount < min_next_bid(self):
            return False, f"Your bid must be at least {min_next_bid(self):,} BP."
        if self.buy_now and amount >= self.buy_now:
            return False, f"That's at least the Buy Now price: press **Buy Now** for {self.buy_now:,} BP instead."
        if users.ensure_user_record(bidder.id).get("bp", 0) < amount:
            return False, f"You only have {users.ensure_user_record(bidder.id).get('bp', 0):,} BP."
        users.adjust_bp(bidder.id, -amount)
        if self.bidder is not None:
            users.adjust_bp(self.bidder.id, self.bid)  # outbid: refund
        self.bidder = battle.Trainer(bidder.id, bidder.display_name)
        self.bid = amount
        self.bids += 1
        extended = ""
        if self.expires_at - now < ANTI_SNIPE:
            self.expires_at = now + ANTI_SNIPE
            extended = f" The auction was extended by {ANTI_SNIPE // 60} minutes."
        self.save()
        return True, f"🔨 {bidder.display_name} bid {amount:,} BP!{extended}"

    def settle(self, buyer=None) -> List[str]:
        """End the auction: pay out and hand over the lot. Returns lines for the result."""
        if self.done:
            return []
        self._finish()
        name = self.lot_name()
        if buyer is not None:  # Buy Now: the buyer has already paid
            self.bidder, self.bid = battle.Trainer(buyer.id, buyer.display_name), self.buy_now
        if self.bidder is None:
            self._deliver(self.seller.id)
            return [f"Nobody bid, so **{name}** went back to {self.seller.display_name}."]
        fee = fee_for(self.bid)
        self._deliver(self.bidder.id)
        if self.seller.id in USERS:
            users.adjust_bp(self.seller.id, self.bid - fee)
        return [f"🎉 **{self.bidder.display_name}** won **{name}** for {self.bid:,} BP!",
                f"🪙 {self.seller.display_name} received {self.bid - fee:,} BP ({fee:,} BP fee)."]

    async def _close_message(self, lines: List[str], title: str, interaction: Optional[discord.Interaction] = None):
        em = self.embed()
        em.title = f"{title}: {self.lot_name()}"[:256]
        em.description = "\n".join(lines)
        em.color = 0x2ECC71 if self.bidder else 0x99AAB5
        em.set_footer(text="Auction closed")
        if interaction is not None:
            await interaction.response.edit_message(embed=em, view=None)
        elif self.message is not None:
            try:
                await self.message.edit(embed=em, view=None)
            except discord.HTTPException:
                pass
        mentions = [f"<@{uid}>" for uid in {self.seller.id, getattr(self.bidder, "id", None)} if uid]
        channel = getattr(self.message, "channel", None)
        if channel is not None and self.bidder is not None:
            try:
                await channel.send(f"{' '.join(mentions)} {lines[0]}",
                                   allowed_mentions=discord.AllowedMentions(users=True))
            except discord.HTTPException:
                pass

    async def expire(self) -> None:
        if self.done:
            return
        lines = self.settle()
        await self._close_message(lines, "💰 Sold" if self.bidder else "💰 Unsold")

    # ------------------------------------------------------------- buttons
    async def check(self, interaction: discord.Interaction) -> bool:
        db.set_scope(self.scope)  # the auction's own economy, whatever the server is set to now
        users.register(interaction.user)
        if self.done:
            await ephemeral(interaction, "This auction has ended.")
            return False
        return True

    @discord.ui.button(label="Bid", emoji="🔨", style=discord.ButtonStyle.primary, custom_id="mew:auction:bid")
    async def bid_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id == self.seller.id:
            await ephemeral(interaction, "You can't bid on your own auction.")
            return
        await interaction.response.send_modal(BidModal(self))

    @discord.ui.button(label="Buy Now", emoji="🛒", style=discord.ButtonStyle.success, custom_id="mew:auction:buy")
    async def buy_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid == self.seller.id:
            await ephemeral(interaction, "You can't buy your own auction.")
            return
        if users.ensure_user_record(uid).get("bp", 0) < self.buy_now:
            await ephemeral(interaction, f"You need {self.buy_now:,} BP to buy this.")
            return
        users.adjust_bp(uid, -self.buy_now)
        if self.bidder is not None:
            users.adjust_bp(self.bidder.id, self.bid)  # refund the top bidder
        lines = self.settle(buyer=interaction.user)
        await self._close_message(lines, "🛒 Bought", interaction)

    @discord.ui.button(label="Details", emoji="🔎", style=discord.ButtonStyle.secondary, custom_id="mew:auction:info")
    async def info_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        mon = self.mon()
        if mon is None:
            await ephemeral(interaction, embed=self.embed())
            return
        await ephemeral(interaction, embed=embeds.pokemon_summary(mon))

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, custom_id="mew:auction:cancel")
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.seller.id:
            await ephemeral(interaction, "Only the seller can cancel an auction.")
            return
        if self.bidder is not None:
            await ephemeral(interaction, "Someone has already bid, so this auction can't be cancelled.")
            return
        lines = self.settle()
        await self._close_message(["The seller cancelled the auction."] + lines, "💰 Cancelled", interaction)


class BidModal(ScopedModal):
    def __init__(self, listing: Listing):
        super().__init__(title="Place a bid")
        self.listing = listing
        self.amount = discord.ui.TextInput(label=f"Your bid in BP (at least {min_next_bid(listing):,})",
                                           default=str(min_next_bid(listing)), max_length=9)
        self.add_item(self.amount)

    async def on_submit(self, interaction: discord.Interaction):
        db.set_scope(self.listing.scope)
        raw = (self.amount.value or "").replace(",", "").strip()
        if not raw.isdigit() or int(raw) > MAX_BP:
            await ephemeral(interaction, "Enter a whole number of BP.")
            return
        ok, text = self.listing.place_bid(interaction.user, int(raw))
        if not ok:
            await ephemeral(interaction, text)
            return
        await self.listing.refresh(interaction, text)


# ---------------------------------------------------------------- commands
def active(scope: Optional[str] = None) -> List[Listing]:
    scope = db.current_scope() if scope is None else scope
    return sorted((v for v in persist.tracked() if isinstance(v, Listing) and v.scope == scope and not v.done),
                  key=lambda v: v.expires_at)


def take_lot(uid: int, pokemon: Optional[int], item: Optional[str], qty: int) -> Tuple[Optional[dict], str]:
    """Take the lot from the seller. Returns (lot, error)."""
    if (pokemon is None) == (not item):
        return None, "Choose either a Pokémon or an item to sell."
    user = users.ensure_user_record(uid)
    if pokemon is not None:
        if battle.user_in_battle(uid):
            return None, "Finish your battle first."
        pos, mon = users.get_collection_mon(uid, pokemon)
        if mon is None:
            return None, "I couldn't find that Pokémon in your collection. Check `/box`."
        if len(user.get("pokemon", [])) <= 1:
            return None, "You can't sell your last Pokémon."
        user["pokemon"] = [p for p in user["pokemon"] if p.get("uid") != mon.instance_id]
        user["party"] = [p for p in user.get("party", []) if p != mon.instance_id]
        USERS[uid] = user
        USERS.save_item(uid)
        return {"kind": "pokemon", "data": mon.to_dict()}, ""
    key, _ = economy.resolve_item(item)
    if not key:
        return None, "I don't know that item."
    if not economy.user_spend_item(uid, key, qty):
        have = user.get("items", {}).get(key, 0)
        return None, f"You only have {have} {ITEMS[key]['name']}."
    return {"kind": "item", "key": key, "qty": qty}, ""


async def sell(interaction: discord.Interaction, pokemon: Optional[int], item: Optional[str], quantity: int,
               starting_bid: int, buy_now: Optional[int], hours: int) -> Optional[str]:
    """Start an auction. Returns an error message, or None once it's posted."""
    uid = interaction.user.id
    if len([v for v in active() if v.seller.id == uid]) >= MAX_LISTINGS:
        return f"You can have at most {MAX_LISTINGS} auctions running at once."
    if buy_now is not None and buy_now <= starting_bid:
        return "The Buy Now price has to be higher than the starting bid."
    if hours not in DURATIONS:
        hours = 24
    config = guild_config.get(interaction.guild_id) if interaction.guild_id else {}
    channel = None
    if interaction.guild is not None:
        channel = interaction.guild.get_channel(config.get("auction_channel") or 0)
    channel = channel or interaction.channel
    lot, error = take_lot(uid, pokemon, item, quantity)
    if error:
        return error
    listing = Listing(interaction.user, lot, starting_bid, buy_now, hours)
    try:
        message = await channel.send(embed=listing.embed(f"📣 **{interaction.user.display_name}** is selling!"),
                                     view=listing)
    except discord.HTTPException:
        listing._deliver(uid)  # give it back
        return f"I can't post in {channel.mention}. Ask an admin to check my permissions."
    listing.attach(message)
    await ephemeral(interaction, f"✅ Your auction for **{listing.lot_name()}** is up: {message.jump_url}")
    return None


def list_embed(member) -> discord.Embed:
    listings = active()
    em = discord.Embed(title="💰 Auction House", color=0xE5A50A)
    if not listings:
        em.description = "Nothing is up for auction right now. Sell something with `/auction sell`."
        return em
    lines = []
    for listing in listings[:15]:
        price = f"{listing.bid:,} BP ({listing.bids} bids)" if listing.bidder else f"from {listing.start_bid:,} BP"
        mine = " · *yours*" if listing.seller.id == member.id else (
            " · *you're winning*" if listing.bidder and listing.bidder.id == member.id else "")
        link = f"[{listing.lot_name()}]({listing.message.jump_url})" if getattr(listing.message, "jump_url", None) \
            else listing.lot_name()
        lines.append(f"**{link}** · {price} · ends <t:{int(listing.expires_at)}:R>{mine}")
    em.description = "\n".join(lines)[:4000]
    if len(listings) > 15:
        em.set_footer(text=f"…and {len(listings) - 15} more")
    return em


@persist.restorer(KIND)
async def _restore(client, message_id: int, channel_id: Optional[int], state: dict) -> None:
    seller = battle.Trainer(*state["seller"])
    listing = Listing(seller, state["lot"], state["start_bid"], state.get("buy_now"), state.get("hours", 24),
                      expires_at=state["expires_at"], scope=state.get("scope", ""))
    listing.bid = state.get("bid", 0)
    listing.bids = state.get("bids", 0)
    listing.bidder = battle.Trainer(*state["bidder"]) if state.get("bidder") else None
    listing.message = client.get_partial_messageable(channel_id).get_partial_message(message_id)
    client.add_view(listing, message_id=message_id)
    persist.track(listing)
