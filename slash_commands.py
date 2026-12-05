"""
Every slash command the bot offers. main.py calls register(tree).
"""
from __future__ import annotations

import os
import random
import time
from typing import List, Optional

import discord
from discord import app_commands

import auction
import battle
import box_view
import classes
import db
import dex
import dex_view
import economy
import embeds
import encounters
import guild_config
import gyms
import quests
import ranked
import setup_dashboard
import spawns
import starters
import trade
import users
from views import ScopedView
from discobot_modules import action_timers
from discobot_modules.action_timers import Action_Timer
from discobot_modules.graphics import moon_bar

# Bot owners can use economy-changing admin commands (user data is shared across servers).
BOT_OWNERS = {145031705303056384, 291107598030340106}
BOT_OWNERS |= {int(x) for x in os.environ.get("BOT_OWNERS", "").replace(",", " ").split() if x.isdigit()}

TYPE_CHOICES = [app_commands.Choice(name=t, value=t) for t in sorted(
    ["Normal", "Fire", "Water", "Electric", "Grass", "Ice", "Fighting", "Poison", "Ground", "Flying",
     "Psychic", "Bug", "Rock", "Ghost", "Dragon", "Dark", "Steel", "Fairy"])]
STAT_CHOICES = [app_commands.Choice(name=label, value=key) for key, label in users.STAT_DISPLAY.items()]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

INVITE_PERMISSIONS = discord.Permissions(
    view_channel=True, send_messages=True, embed_links=True, attach_files=True,
    read_message_history=True, manage_channels=True,
)
INVITE_PERMISSION_NAMES = ("View Channels", "Send Messages", "Embed Links", "Attach Files",
                           "Read Message History", "Manage Channels (only for /setup → Quick Setup)")


def invite_url(app_id: int) -> str:
    """The link that adds the bot (and its slash commands) to a server."""
    return discord.utils.oauth_url(app_id, permissions=INVITE_PERMISSIONS,
                                   scopes=("bot", "applications.commands"))


async def send(interaction: discord.Interaction, reply: users.Reply = None, *, content: str = None,
               embed: discord.Embed = None, ephemeral: bool = False, view: discord.ui.View = None) -> None:
    if reply is not None:
        content, embed, ephemeral = reply.content, reply.embed, reply.ephemeral or ephemeral
    kwargs = {"ephemeral": ephemeral}
    if embed is not None:
        kwargs["embed"] = embed
    if view is not None:
        kwargs["view"] = view
    if interaction.response.is_done():
        await interaction.followup.send(content, **kwargs)
    else:
        await interaction.response.send_message(content, **kwargs)


def _rank(name: str, current: str) -> Optional[int]:
    name_l, cur = name.lower(), current.lower().strip()
    if not cur:
        return 1
    if name_l.startswith(cur):
        return 0
    if cur in name_l:
        return 1
    return None


def _autocomplete(names: List[str], current: str, limit: int = 25) -> List[app_commands.Choice[str]]:
    scored = [(r, n) for n in names if (r := _rank(n, current)) is not None]
    scored.sort(key=lambda e: (e[0], len(e[1]), e[1]))
    return [app_commands.Choice(name=n[:100], value=n[:100]) for _, n in scored[:limit]]


_SPECIES_NAMES = sorted(s["name"] for s in dex.species_data().values())
_MOVE_NAMES = sorted(m["name"] for m in dex.moves_data().values())
_ABILITY_NAMES = sorted(a["name"] for a in dex.abilities_data().values())


async def species_autocomplete(interaction: discord.Interaction, current: str):
    if current.strip().isdigit():
        data = dex.get_species(int(current))
        return [app_commands.Choice(name=f"#{int(current)} {data['name']}", value=data["name"])] if data else []
    return _autocomplete(_SPECIES_NAMES, current)


def _seen_numbers(uid: int) -> set:
    return set(db.USERS[uid].get("dex_seen", [])) if uid in db.USERS else set()


async def seen_species_autocomplete(interaction: discord.Interaction, current: str):
    """Only Pokémon this trainer has come across, so the Pokédex doesn't spoil the rest."""
    seen = _seen_numbers(interaction.user.id)
    if current.strip().isdigit():
        data = dex.get_species(int(current))
        known = data and int(current) in seen
        return [app_commands.Choice(name=f"#{int(current)} {data['name']}", value=data["name"])] if known else []
    names = [s["name"] for s in dex.species_data().values() if s.get("num") in seen]
    return _autocomplete(sorted(names), current)


async def move_autocomplete(interaction: discord.Interaction, current: str):
    return _autocomplete(_MOVE_NAMES, current)


async def ability_autocomplete(interaction: discord.Interaction, current: str):
    return _autocomplete(_ABILITY_NAMES, current)


async def item_autocomplete(interaction: discord.Interaction, current: str):
    choices = []
    for key in economy.all_item_keys():
        item = db.ITEMS[key]
        label = f"{item['name']} — {item['price']} BP"
        if _rank(label, current) is not None:
            choices.append(app_commands.Choice(name=label, value=key))
    return choices[:25]


async def bag_item_autocomplete(interaction: discord.Interaction, current: str):
    uid = interaction.user.id
    if uid not in db.USERS:
        return []
    choices = []
    for key, qty in db.USERS[uid].get("items", {}).items():
        if qty > 0 and key in db.ITEMS and db.ITEMS[key].get("category") == "evolution":
            label = f"{db.ITEMS[key]['name']} ×{qty}"
            if _rank(label, current) is not None:
                choices.append(app_commands.Choice(name=label, value=key))
    return choices[:25]


async def holdable_autocomplete(interaction: discord.Interaction, current: str):
    uid = interaction.user.id
    choices = []
    for key in users.holdable_items(uid):
        item = db.ITEMS[key]
        label = f"{item['name']} ×{db.USERS[uid]['items'][key]}"
        if _rank(label, current) is not None:
            choices.append(app_commands.Choice(name=label, value=key))
    return choices[:25]


async def any_bag_item_autocomplete(interaction: discord.Interaction, current: str):
    uid = interaction.user.id
    if uid not in db.USERS:
        return []
    choices = []
    for key, qty in db.USERS[uid].get("items", {}).items():
        if qty > 0 and key in db.ITEMS:
            label = f"{db.ITEMS[key]['name']} ×{qty}"
            if _rank(label, current) is not None:
                choices.append(app_commands.Choice(name=label, value=key))
    return choices[:25]


async def collection_autocomplete(interaction: discord.Interaction, current: str):
    return [app_commands.Choice(name=label, value=idx) for label, idx in users.collection_choices(interaction.user.id, current)]


async def learnable_autocomplete(interaction: discord.Interaction, current: str):
    index = getattr(interaction.namespace, "pokemon", None)
    return [app_commands.Choice(name=label[:100], value=value)
            for label, value in users.learnable_move_choices(interaction.user.id, index, current)]


async def evolution_target_autocomplete(interaction: discord.Interaction, current: str):
    index = getattr(interaction.namespace, "pokemon", None)
    mon = users.get_collection_mon(interaction.user.id, index)[1] if index else None
    names = [t.name for t in mon.species.evolutions()] if mon else []
    return _autocomplete(names, current)


def _is_owner(user) -> bool:
    return user.id in BOT_OWNERS


def _can_edit_economy(interaction: discord.Interaction) -> bool:
    """Bot owners always; server admins too when the server keeps its own profiles."""
    if _is_owner(interaction.user):
        return True
    perms = getattr(interaction.user, "guild_permissions", None)
    is_admin = bool(perms and (perms.manage_guild or perms.administrator))
    return is_admin and db.current_scope() != db.GLOBAL_SCOPE


ECONOMY_DENIED = ("Only bot owners can do that here, because profiles in this server are shared with other servers. "
                  "Server admins can do it if the server switches to separate profiles in `/setup`.")

GYM_CHOICES = [app_commands.Choice(name=f"{g.name} ({g.type})", value=g.key) for g in gyms.GYMS]
GYM_CHOICES.append(app_commands.Choice(name="Pokémon League (Elite Four & Champion)", value="league"))


class QuestView(ScopedView):
    def __init__(self, owner_id: int):
        super().__init__(timeout=600)
        self.owner_id = owner_id

    async def check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("These aren't your quests. Use `/quests`.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Claim rewards", emoji="🎁", style=discord.ButtonStyle.success)
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        bp, items, names = quests.claim(interaction.user.id)
        if not names:
            note = "Nothing to claim yet. Keep going!"
        else:
            gifts = [f"{qty}× {db.ITEMS[k]['name']}" for k, qty in items.items() if k in db.ITEMS]
            note = f"🎁 Claimed {len(names)} quest(s): **+{bp} BP**" + (f", {', '.join(gifts)}" if gifts else "")
        await interaction.response.edit_message(embed=quests.quests_embed(interaction.user, note), view=self)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def register(tree: app_commands.CommandTree) -> None:
    """Attach every command to the tree."""

    async def _register_user(interaction: discord.Interaction) -> bool:
        # Pick this server's profiles (shared or separate), and give everyone a profile automatically.
        db.use_guild(interaction.guild_id)
        users.register(interaction.user)
        return True

    tree.interaction_check = _register_user

    # -- General ---------------------------------------------------------
    @tree.command(name="help", description="How to play and a list of every command")
    async def help_cmd(interaction: discord.Interaction):
        await send(interaction, embed=embeds.help(), ephemeral=True)

    @tree.command(name="invite", description="Get a link to add Mew to another server")
    async def invite_cmd(interaction: discord.Interaction):
        app_id = getattr(interaction.client, "application_id", None) or getattr(interaction.client.user, "id", None)
        if not app_id:
            await send(interaction, content="I'm still starting up. Try again in a moment.", ephemeral=True)
            return
        url = invite_url(app_id)
        em = discord.Embed(
            title="📨 Invite Mew to your server",
            description=("Press the button, pick a server you manage, and press **Authorize**.\n\n"
                         "Then run **`/setup`** in that server to choose (or create) the spawn and battle channels."),
            color=0xE12005,
        )
        em.add_field(name="Permissions Mew asks for", inline=False, value=", ".join(INVITE_PERMISSION_NAMES))
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Add Mew to a server", emoji="➕", url=url))
        await send(interaction, embed=em, view=view, ephemeral=True)

    @tree.command(name="dev", description="About the bot's creator and its source code")
    async def dev_cmd(interaction: discord.Interaction):
        await send(interaction, embed=embeds.plug())

    @tree.command(name="profile", description="Show a trainer card")
    @app_commands.describe(trainer="Whose profile to show (default: you)")
    async def profile_cmd(interaction: discord.Interaction, trainer: Optional[discord.Member] = None):
        target = trainer or interaction.user
        if target.bot:
            await send(interaction, content="Bots don't have trainer cards.", ephemeral=True)
            return
        new = users.register(target) and target == interaction.user
        content = "Welcome to the community! You got 5 Poké Balls." if new else None
        if target == interaction.user and starters.can_choose(target.id):
            content = (content + " " if content else "") + "Choose your first partner Pokémon with `/starter`!"
        await send(interaction, content=content, embed=embeds.profile(target))

    @tree.command(name="starter", description="Choose your first partner Pokémon (any starter from any region)")
    async def starter_cmd(interaction: discord.Interaction):
        users.register(interaction.user)
        if not starters.can_choose(interaction.user.id):
            await send(interaction, ephemeral=True, content=(
                "You've already started your adventure! Starters are for trainers with no Pokémon yet."))
            return
        await send(interaction, embed=starters.region_embed("kanto"), view=starters.StarterView(interaction.user),
                   ephemeral=True)

    # -- Pokédex ---------------------------------------------------------
    @tree.command(name="dex", description="Look up a Pokédex entry, or see your Pokédex progress")
    @app_commands.describe(pokemon="Name or National Dex number (leave empty for your progress)",
                           shiny="Show the shiny sprite")
    @app_commands.autocomplete(pokemon=seen_species_autocomplete)
    async def dex_cmd(interaction: discord.Interaction, pokemon: Optional[str] = None, shiny: bool = False):
        if not pokemon:
            await dex_view.open_dex(interaction)
            return
        if pokemon.strip().isdigit():
            number = int(pokemon)
            if not 1 <= number <= dex.MAX_DEX:
                await send(interaction, content=f"The National Pokédex goes from #1 to #{dex.MAX_DEX}.", ephemeral=True)
                return
            species = classes.Species.load_index(number)
        else:
            data, suggestions = dex.search_species(pokemon)
            species = classes.Species.load_index(data["id"]) if data else None
            seen = _seen_numbers(interaction.user.id)
            if species is None or species.pokedex_number not in seen:
                # Same answer for unseen and made-up names, and only seen names as hints: no spoilers.
                known = {s["name"] for s in dex.species_data().values() if s.get("num") in seen}
                suggestions = [s for s in suggestions if s in known]
                hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
                await send(interaction, ephemeral=True, content=(
                    f"There's no Pokémon called \"{pokemon}\" in your Pokédex yet.{hint}\n"
                    "Pokémon appear in your Pokédex once you've come across them in the wild or in battle."))
                return
        await dex_view.open_dex(interaction, species, shiny)

    @tree.command(name="dexmissing", description="List Pokémon you haven't caught yet")
    @app_commands.describe(generation="Only this generation (1-9)", page="Page number")
    async def dexmissing_cmd(interaction: discord.Interaction, generation: Optional[app_commands.Range[int, 1, 9]] = None,
                             page: app_commands.Range[int, 1, 100] = 1):
        await send(interaction, embed=embeds.dex_missing(interaction.user, generation, page), ephemeral=True)

    @tree.command(name="move", description="Look up a move")
    @app_commands.autocomplete(name=move_autocomplete)
    async def move_cmd(interaction: discord.Interaction, name: str):
        found, suggestions = dex.search_move(name)
        if not found:
            hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
            await send(interaction, content=f"I couldn't find that move.{hint}", ephemeral=True)
            return
        await send(interaction, embed=embeds.move_info(found))

    @tree.command(name="ability", description="Look up an ability")
    @app_commands.autocomplete(name=ability_autocomplete)
    async def ability_cmd(interaction: discord.Interaction, name: str):
        found, suggestions = dex.search_ability(name)
        if not found:
            hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
            await send(interaction, content=f"I couldn't find that ability.{hint}", ephemeral=True)
            return
        await send(interaction, embed=embeds.ability_info(found))

    @tree.command(name="type", description="Type matchups for a type, two types, or a Pokémon")
    @app_commands.describe(type1="A type", type2="Optional second type", pokemon="Or: a Pokémon's typing")
    @app_commands.choices(type1=TYPE_CHOICES, type2=TYPE_CHOICES)
    @app_commands.autocomplete(pokemon=seen_species_autocomplete)
    async def type_cmd(interaction: discord.Interaction, type1: Optional[app_commands.Choice[str]] = None,
                       type2: Optional[app_commands.Choice[str]] = None, pokemon: Optional[str] = None):
        if pokemon:
            data, suggestions = dex.search_species(pokemon)
            seen = _seen_numbers(interaction.user.id)
            if data and data.get("num") not in seen:
                await send(interaction, ephemeral=True,
                           content="You haven't come across that Pokémon yet, so its typing is a mystery!")
                return
            suggestions = [s for s in suggestions
                           if s in {d["name"] for d in dex.species_data().values() if d.get("num") in seen}]
            if not data:
                hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
                await send(interaction, content=f"I don't know that Pokémon.{hint}", ephemeral=True)
                return
            await send(interaction, embed=embeds.type_info(data["types"], f"{data['name']} ({' / '.join(data['types'])})"))
            return
        types = [t.value for t in (type1, type2) if t is not None]
        types = list(dict.fromkeys(types))
        if not types:
            await send(interaction, content="Pick a type (or a Pokémon).", ephemeral=True)
            return
        await send(interaction, embed=embeds.type_info(types, " / ".join(types)))

    # -- Your Pokémon ----------------------------------------------------
    @tree.command(name="summary", description="Stats, IVs, EVs, nature and moves of one of your Pokémon")
    @app_commands.describe(pokemon="Which Pokémon (start typing to search your collection)")
    @app_commands.autocomplete(pokemon=collection_autocomplete)
    async def summary_cmd(interaction: discord.Interaction, pokemon: int = 1):
        await send(interaction, users.summary(interaction.user.id, pokemon))

    @tree.command(name="box", description="Browse all your Pokémon and swap them in and out of your party")
    @app_commands.describe(search="Name, type or shiny", page="Page number")
    async def box_cmd(interaction: discord.Interaction, search: Optional[str] = None,
                      page: app_commands.Range[int, 1, 500] = 1):
        view = box_view.BoxView(interaction.user, page=page, search=(search or "").strip()[:40])
        await send(interaction, embed=view.embed(), view=view, ephemeral=True)

    party = app_commands.Group(name="party", description="View and edit your battle party")

    @party.command(name="view", description="Show your party and collection")
    async def party_view(interaction: discord.Interaction):
        await send(interaction, users.party_action(interaction.user, "view"),
                   view=box_view.PartyShortcut(interaction.user))

    @party.command(name="add", description="Add a Pokémon from your collection to your party")
    @app_commands.autocomplete(pokemon=collection_autocomplete)
    async def party_add(interaction: discord.Interaction, pokemon: int):
        await send(interaction, users.party_action(interaction.user, "add", pokemon))

    @party.command(name="remove", description="Remove a party member")
    async def party_remove(interaction: discord.Interaction, slot: app_commands.Range[int, 1, 6]):
        await send(interaction, users.party_action(interaction.user, "remove", slot))

    @party.command(name="swap", description="Swap two party slots (slot 1 leads in battle)")
    async def party_swap(interaction: discord.Interaction, slot_a: app_commands.Range[int, 1, 6],
                         slot_b: app_commands.Range[int, 1, 6]):
        await send(interaction, users.party_action(interaction.user, "swap", slot_a, slot_b))

    @party.command(name="auto", description="Fill your party with your first six Pokémon")
    async def party_auto(interaction: discord.Interaction):
        await send(interaction, users.party_action(interaction.user, "auto"))

    tree.add_command(party)

    @tree.command(name="train", description=f"Spend BP to EV-train a party member ({users.TRAINING_COST} BP per session, +4 EVs)")
    @app_commands.choices(stat=STAT_CHOICES)
    async def train_cmd(interaction: discord.Interaction, slot: app_commands.Range[int, 1, 6],
                        stat: app_commands.Choice[str], sessions: app_commands.Range[int, 1, 63] = 1):
        await send(interaction, users.train(interaction.user.id, slot, stat.value, sessions))

    @tree.command(name="moves", description="What a Pokémon knows and can learn")
    @app_commands.autocomplete(pokemon=collection_autocomplete)
    async def moves_cmd(interaction: discord.Interaction, pokemon: int):
        await send(interaction, users.moves_view(interaction.user.id, pokemon), ephemeral=True)

    @tree.command(name="learn", description="Teach a move (level-up moves are free, TM/tutor moves cost BP)")
    @app_commands.describe(forget_slot="Which move (1-4) to forget if it already knows four")
    @app_commands.autocomplete(pokemon=collection_autocomplete, move=learnable_autocomplete)
    async def learn_cmd(interaction: discord.Interaction, pokemon: int, move: str,
                        forget_slot: Optional[app_commands.Range[int, 1, 4]] = None):
        await send(interaction, users.learn_move(interaction.user.id, pokemon, move, forget_slot))

    @tree.command(name="evolve", description="Evolve a Pokémon (use an item, or pick which evolution)")
    @app_commands.describe(item="Evolution item from your bag", into="Which evolution, if there's a choice")
    @app_commands.autocomplete(pokemon=collection_autocomplete, item=bag_item_autocomplete, into=evolution_target_autocomplete)
    async def evolve_cmd(interaction: discord.Interaction, pokemon: int, item: Optional[str] = None,
                         into: Optional[str] = None):
        await send(interaction, users.evolve(interaction.user.id, pokemon, item, into))

    @tree.command(name="nickname", description="Give a Pokémon a nickname (leave empty to clear it)")
    @app_commands.autocomplete(pokemon=collection_autocomplete)
    async def nickname_cmd(interaction: discord.Interaction, pokemon: int,
                           name: Optional[app_commands.Range[str, 1, 20]] = None):
        await send(interaction, users.set_nickname(interaction.user.id, pokemon, name))

    @tree.command(name="release", description="Release a Pokémon into the wild (permanent!)")
    @app_commands.autocomplete(pokemon=collection_autocomplete)
    async def release_cmd(interaction: discord.Interaction, pokemon: int, confirm: bool = False):
        await send(interaction, users.release(interaction.user.id, pokemon, confirm))

    @tree.command(name="hold", description="Give one of your Pokémon a held item or berry from your bag")
    @app_commands.describe(pokemon="Which Pokémon", item="Held item or berry from your bag")
    @app_commands.autocomplete(pokemon=collection_autocomplete, item=holdable_autocomplete)
    async def hold_cmd(interaction: discord.Interaction, pokemon: int, item: str):
        await send(interaction, users.give_item(interaction.user.id, pokemon, item))

    @tree.command(name="takeitem", description="Take a Pokémon's held item and put it back in your bag")
    @app_commands.autocomplete(pokemon=collection_autocomplete)
    async def takeitem_cmd(interaction: discord.Interaction, pokemon: int):
        await send(interaction, users.take_item(interaction.user.id, pokemon))

    # -- Trading, daily & quests ----------------------------------------
    @tree.command(name="trade", description="Trade Pokémon and BP with another trainer")
    @app_commands.describe(partner="Who to trade with", pokemon="Pokémon you're offering (optional, you can set it later)",
                           bp="BP you're offering (optional)")
    @app_commands.autocomplete(pokemon=collection_autocomplete)
    @app_commands.guild_only()
    async def trade_cmd(interaction: discord.Interaction, partner: discord.Member, pokemon: Optional[int] = None,
                        bp: app_commands.Range[int, 0, 1_000_000] = 0):
        error = await trade.start(interaction, partner, pokemon, bp)
        if error:
            await send(interaction, content=error, ephemeral=True)

    @tree.command(name="daily", description="Claim your daily reward (come back every day to build a streak)")
    async def daily_cmd(interaction: discord.Interaction):
        ok, embed = quests.claim_daily(interaction.user.id)
        await send(interaction, embed=embed, ephemeral=not ok)

    @tree.command(name="quests", description="Your daily and weekly quests")
    async def quests_cmd(interaction: discord.Interaction):
        await send(interaction, embed=quests.quests_embed(interaction.user), view=QuestView(interaction.user.id),
                   ephemeral=True)

    # -- Gyms --------------------------------------------------------------
    gym = app_commands.Group(name="gym", description="Gym leaders, the Elite Four and the Champion")

    @gym.command(name="list", description="Gyms, your badges and the Pokémon League")
    async def gym_list(interaction: discord.Interaction):
        await send(interaction, embed=gyms.gyms_embed(interaction.user))

    @gym.command(name="challenge", description="Battle the next gym leader (or pick one to rematch, or the League)")
    @app_commands.describe(leader="Leave empty for your next gym, or the League once you have 8 badges")
    @app_commands.choices(leader=GYM_CHOICES)
    async def gym_challenge(interaction: discord.Interaction, leader: Optional[app_commands.Choice[str]] = None):
        error = await gyms.challenge(interaction, leader.value if leader else None)
        if error:
            await send(interaction, content=error, ephemeral=True)

    tree.add_command(gym)

    # -- Auction house ---------------------------------------------------
    auction_group = app_commands.Group(name="auction", description="Buy and sell Pokémon and items",
                                       guild_only=True)

    @auction_group.command(name="sell", description="Put a Pokémon or items up for auction")
    @app_commands.describe(pokemon="A Pokémon from your collection", item="Or an item from your bag",
                           quantity="How many of the item", starting_bid="The lowest first bid, in BP",
                           buy_now="Optional price to win straight away", duration="How long the auction runs")
    @app_commands.autocomplete(pokemon=collection_autocomplete, item=any_bag_item_autocomplete)
    @app_commands.choices(duration=[app_commands.Choice(name=label, value=hours)
                                    for hours, label in auction.DURATIONS.items()])
    async def auction_sell(interaction: discord.Interaction, starting_bid: app_commands.Range[int, 1, 10_000_000],
                           pokemon: Optional[int] = None, item: Optional[str] = None,
                           quantity: app_commands.Range[int, 1, 99] = 1,
                           buy_now: Optional[app_commands.Range[int, 2, 10_000_000]] = None,
                           duration: Optional[app_commands.Choice[int]] = None):
        error = await auction.sell(interaction, pokemon, item, quantity, starting_bid, buy_now,
                                   duration.value if duration else 24)
        if error:
            await send(interaction, content=error, ephemeral=True)

    @auction_group.command(name="list", description="See everything up for auction")
    async def auction_list(interaction: discord.Interaction):
        await send(interaction, embed=auction.list_embed(interaction.user), ephemeral=True)

    tree.add_command(auction_group)

    @tree.command(name="teratype", description="Change a Pokémon's Tera Type with a Tera Shard")
    @app_commands.describe(pokemon="A Pokémon from your collection", tera_type="Its new Tera Type")
    @app_commands.autocomplete(pokemon=collection_autocomplete)
    @app_commands.choices(tera_type=[app_commands.Choice(name=t, value=t) for t in dex.TYPE_EMOJI])
    async def teratype_cmd(interaction: discord.Interaction, pokemon: int, tera_type: app_commands.Choice[str]):
        await send(interaction, users.set_tera_type(interaction.user.id, pokemon, tera_type.value))

    # -- Shop ------------------------------------------------------------
    @tree.command(name="shop", description="The PokéMart")
    @app_commands.choices(category=[
        app_commands.Choice(name="Poké Balls & Medicine", value="main"),
        app_commands.Choice(name="Poké Balls", value="ball"),
        app_commands.Choice(name="Medicine", value="medicine"),
        app_commands.Choice(name="Held items", value="held"),
        app_commands.Choice(name="Berries", value="berry"),
        app_commands.Choice(name="Evolution items", value="evolution"),
        app_commands.Choice(name="Mega Stones", value="mega"),
        app_commands.Choice(name="Z-Crystals & Tera Shards", value="zcrystal"),
    ])
    async def shop_cmd(interaction: discord.Interaction, category: Optional[app_commands.Choice[str]] = None):
        cat = category.value if category and category.value != "main" else None
        await send(interaction, embed=embeds.shop(cat), ephemeral=True)

    @tree.command(name="buy", description="Buy items with BP")
    @app_commands.autocomplete(item=item_autocomplete)
    async def buy_cmd(interaction: discord.Interaction, item: str, quantity: app_commands.Range[int, 1, 99] = 1):
        key, suggestions = economy.resolve_item(item)
        if not key:
            hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
            await send(interaction, content=f"That item isn't in stock.{hint}", ephemeral=True)
            return
        ok, text = economy.purchase(interaction.user.id, key, quantity)
        await send(interaction, content=text, ephemeral=not ok)

    @tree.command(name="bag", description="Your items")
    async def bag_cmd(interaction: discord.Interaction):
        await send(interaction, embed=embeds.bag(interaction.user), ephemeral=True)

    # -- Battles ---------------------------------------------------------
    @tree.command(name="battle", description="Challenge another trainer to a battle")
    @app_commands.describe(opponent="Who to challenge", level="Set every Pokémon to this level for a fair fight",
                           ranked_battle="Ranked: everyone at Lv50, no bag items, and your rating changes")
    @app_commands.choices(level=[
        app_commands.Choice(name="Lv 50 (VGC style)", value=50),
        app_commands.Choice(name="Lv 100 (Showdown style)", value=100),
        app_commands.Choice(name="Lv 5 (Little Cup)", value=5),
    ])
    @app_commands.rename(ranked_battle="ranked")
    @app_commands.guild_only()
    async def battle_cmd(interaction: discord.Interaction, opponent: discord.Member,
                         level: Optional[app_commands.Choice[int]] = None, ranked_battle: bool = False):
        me = interaction.user
        if opponent.id == me.id:
            await send(interaction, content="You can't battle yourself!", ephemeral=True)
            return
        if opponent.bot:
            await send(interaction, content="Battling bots isn't supported yet.", ephemeral=True)
            return
        users.register(opponent)
        if battle.user_in_battle(me.id):
            await send(interaction, content="You're already in a battle! Finish it or use `/forfeit`.", ephemeral=True)
            return
        if battle.user_in_battle(opponent.id):
            await send(interaction, content=f"{opponent.display_name} is already in a battle.", ephemeral=True)
            return
        if not users.get_party_members(me.id):
            await send(interaction, content="Set up a party with `/party add` before battling!", ephemeral=True)
            return
        if not users.get_party_members(opponent.id):
            await send(interaction, content=f"{opponent.display_name} doesn't have a party ready yet.", ephemeral=True)
            return
        config = guild_config.get(interaction.guild_id)
        arena = interaction.guild.get_channel(config.get("battle_channel") or 0) or interaction.channel
        lvl = ranked.RANKED_LEVEL if ranked_battle else (level.value if level else None)
        view = battle.ChallengeView(me, opponent, lvl, arena, ranked=ranked_battle)
        rules = f" (all Pokémon at Lv{lvl})" if lvl else ""
        if ranked_battle:
            mine, theirs = ranked.stats(me.id)["rating"], ranked.stats(opponent.id)["rating"]
            rules = f" in a **ranked** match ({me.display_name} {mine} vs {opponent.display_name} {theirs}, Lv50, no bag items)"
        await send(interaction, content=f"{opponent.mention}, **{me.display_name}** challenges you to a battle{rules}! "
                                        "You have 2 minutes to accept.", view=view)
        view.attach(await interaction.original_response())

    @tree.command(name="forfeit", description="Give up your current battle")
    async def forfeit_cmd(interaction: discord.Interaction):
        if await battle.forfeit(interaction.user.id):
            await send(interaction, content="🏳️ You forfeited the battle.", ephemeral=True)
        else:
            await send(interaction, content="You're not in a battle.", ephemeral=True)

    @tree.command(name="leaderboard", description="Top trainers")
    @app_commands.choices(board=[
        app_commands.Choice(name="Richest (BP)", value="bp"),
        app_commands.Choice(name="Most Pokémon", value="mons"),
        app_commands.Choice(name="Pokédex completion", value="dex"),
        app_commands.Choice(name="Most wins", value="wins"),
        app_commands.Choice(name="Best win rate", value="wlr"),
        app_commands.Choice(name="Ranked rating", value="ranked"),
        app_commands.Choice(name="Gym badges & Champions", value="badges"),
    ])
    async def leaderboard_cmd(interaction: discord.Interaction, board: Optional[app_commands.Choice[str]] = None):
        boards = {
            "bp": embeds.leaderboard_bp, "mons": embeds.leaderboard_most_mons, "dex": embeds.leaderboard_dex,
            "wins": embeds.leaderboard_wins, "wlr": embeds.leaderboard_wlr,
            "ranked": embeds.leaderboard_ranked, "badges": embeds.leaderboard_badges,
        }
        await send(interaction, embed=boards[board.value if board else "bp"]())

    # -- Fun -------------------------------------------------------------
    @tree.command(name="roll", description="Roll dice, e.g. 2d6")
    async def roll_cmd(interaction: discord.Interaction, dice: str = "1d6"):
        try:
            count, size = (int(x) for x in dice.lower().split("d"))
            if not (1 <= count <= 100 and 2 <= size <= 1000):
                raise ValueError
        except ValueError:
            await send(interaction, content="Use the format `NdM`, like `2d6` (up to 100 dice of up to 1000 sides).",
                       ephemeral=True)
            return
        rolls = [random.randint(1, size) for _ in range(count)]
        result = f"{rolls} = **{sum(rolls)}**" if count > 1 else f"**{rolls[0]}**"
        await send(interaction, content=f"🎲 Rolling {count}d{size}: {result}")

    @tree.command(name="egg", description="EGG TIME 2: a countdown timer")
    async def egg_cmd(interaction: discord.Interaction, seconds: app_commands.Range[int, 1, 3600] = 32):
        await send(interaction, content="EGG TIME 2?")
        message = await interaction.original_response()
        view = EggView(message, seconds, interaction.user)
        await message.edit(view=view)

    # -- Server admin ----------------------------------------------------
    @tree.command(name="setup", description="Server setup dashboard: create channels, pick spawn and battle channels")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def setup_cmd(interaction: discord.Interaction):
        guild = interaction.guild
        await send(interaction, embed=setup_dashboard.dashboard_embed(guild),
                   view=setup_dashboard.SetupDashboard(guild), ephemeral=True)

    admin = app_commands.Group(name="admin", description="Admin tools", guild_only=True,
                               default_permissions=discord.Permissions(manage_guild=True))

    @admin.command(name="spawn", description="Make a wild Pokémon appear now")
    @app_commands.autocomplete(pokemon=species_autocomplete)
    async def admin_spawn(interaction: discord.Interaction, pokemon: Optional[str] = None, shiny: bool = False):
        mon = None
        if pokemon:
            species = classes.Species.load_index(pokemon)
            if species is None:
                await send(interaction, content="Unknown Pokémon.", ephemeral=True)
                return
            mon = classes.Individual(species, level=classes._wild_level(species), shiny=True if shiny else None)
        channel = encounters.pick_spawn_channel(interaction.guild, interaction.channel)
        spawn = None
        if mon is None:
            spawn = spawns.roll_for_channel(interaction.guild_id, channel.id)
            if shiny:
                spawn.mon.shiny = True
        message = await encounters.new_encounter(channel, mon, spawn=spawn)
        await send(interaction, content=f"Spawned: {message.jump_url}", ephemeral=True)

    @admin.command(name="givebp", description="Give or take BP (bot owners, or admins in separate-profile servers)")
    async def admin_givebp(interaction: discord.Interaction, trainer: discord.Member, amount: int):
        if not _can_edit_economy(interaction):
            await send(interaction, content=ECONOMY_DENIED, ephemeral=True)
            return
        users.register(trainer)
        total = users.adjust_bp(trainer.id, amount)
        await send(interaction, content=f"{trainer.display_name} now has {total} BP.", ephemeral=True)

    @admin.command(name="giveitem", description="Give items (bot owners, or admins in separate-profile servers)")
    @app_commands.autocomplete(item=item_autocomplete)
    async def admin_giveitem(interaction: discord.Interaction, trainer: discord.Member, item: str,
                             quantity: app_commands.Range[int, 1, 999] = 1):
        if not _can_edit_economy(interaction):
            await send(interaction, content=ECONOMY_DENIED, ephemeral=True)
            return
        key, _ = economy.resolve_item(item)
        if not key:
            await send(interaction, content="Unknown item.", ephemeral=True)
            return
        users.register(trainer)
        economy.user_gain_item(trainer.id, key, quantity)
        await send(interaction, content=f"Gave {quantity}× {db.ITEMS[key]['name']} to {trainer.display_name}.", ephemeral=True)

    @admin.command(name="givepokemon", description="Give a Pokémon (bot owners, or admins in separate-profile servers)")
    @app_commands.autocomplete(pokemon=species_autocomplete)
    async def admin_givepokemon(interaction: discord.Interaction, trainer: discord.Member, pokemon: str,
                                level: app_commands.Range[int, 1, 100] = 5, shiny: bool = False,
                                nickname: Optional[str] = None):
        if not _can_edit_economy(interaction):
            await send(interaction, content=ECONOMY_DENIED, ephemeral=True)
            return
        species = classes.Species.load_index(pokemon)
        if species is None:
            await send(interaction, content="Unknown Pokémon.", ephemeral=True)
            return
        users.register(trainer)
        mon = classes.Individual(species, nickname=nickname, level=level, shiny=True if shiny else None)
        users.catch_pokemon(trainer.id, mon, "pokeball", count_quest=False)
        await send(interaction, content=f"Gave {mon.display()} to {trainer.display_name}.", ephemeral=True)

    @admin.command(name="save", description="(Bot owners) Save the database to disk")
    async def admin_save(interaction: discord.Interaction):
        if not _is_owner(interaction.user):
            await send(interaction, content="Only bot owners can do that.", ephemeral=True)
            return
        db.save_db()
        await send(interaction, content="Saved database.", ephemeral=True)

    @admin.command(name="shutdown", description="(Bot owners) Save and shut the bot down")
    async def admin_shutdown(interaction: discord.Interaction):
        if not _is_owner(interaction.user):
            await send(interaction, content="Only bot owners can do that.", ephemeral=True)
            return
        await send(interaction, content="Saving database and shutting down…", ephemeral=True)
        db.save_db()
        await interaction.client.close()

    @admin.command(name="sync", description="(Bot owners) Re-sync slash commands")
    async def admin_sync(interaction: discord.Interaction, this_server_only: bool = True):
        if not _is_owner(interaction.user):
            await send(interaction, content="Only bot owners can do that.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        if this_server_only:
            tree.copy_global_to(guild=interaction.guild)
            synced = await tree.sync(guild=interaction.guild)
        else:
            synced = await tree.sync()
        await interaction.followup.send(f"Synced {len(synced)} commands.", ephemeral=True)

    tree.add_command(admin)


class EggView(discord.ui.View):
    """The egg timer, now with buttons instead of reactions."""

    def __init__(self, message: discord.Message, seconds: int, owner):
        super().__init__(timeout=seconds + 120)
        self.message = message
        self.length = seconds
        self.owner = owner
        self.timer = Action_Timer(seconds, self.on_done, self.on_tick)

    async def on_tick(self, seconds: int):
        timestr = time.strftime("%H:%M:%S", time.gmtime(max(0, seconds)))
        em = discord.Embed(title="EGG TIME 2", description=timestr + "\n" + moon_bar(self.length, seconds, 8, "left"),
                           color=0xddd8b8)
        try:
            await self.message.edit(content="", embed=em)
        except discord.HTTPException:
            pass

    async def on_done(self):
        self.stop()
        try:
            await self.message.edit(view=None)
            await self.message.channel.send(f"🥚 {self.owner.mention} your egg is done!")
        except discord.HTTPException:
            pass

    @discord.ui.button(label="Reset", emoji="🔁", style=discord.ButtonStyle.secondary)
    async def reset(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.timer.current_time = self.timer.length
        await interaction.response.defer()

    @discord.ui.button(label="Cancel", emoji="❌", style=discord.ButtonStyle.danger)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.timer in action_timers.active_timers:
            self.timer.cancel()
        self.stop()
        em = discord.Embed(title="EGG CANCELED", description="Egg was stopped by a user :/", color=0xeea898)
        await interaction.response.edit_message(content="", embed=em, view=None)
