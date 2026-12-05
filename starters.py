"""
Choosing a first partner: every starter from every region, plus Pikachu and
Eevee. A trainer can pick one with /starter while they have no Pokémon and
haven't picked before (so a fresh profile, or one that was reset).
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import discord

import classes
import dex
import embeds
import users
from db import USERS
from views import ScopedView

STARTER_LEVEL = 5

# (key, label, emoji, species)
REGIONS: List[Tuple[str, str, str, Tuple[str, ...]]] = [
    ("kanto", "Kanto (Gen 1)", "1️⃣", ("Bulbasaur", "Charmander", "Squirtle")),
    ("johto", "Johto (Gen 2)", "2️⃣", ("Chikorita", "Cyndaquil", "Totodile")),
    ("hoenn", "Hoenn (Gen 3)", "3️⃣", ("Treecko", "Torchic", "Mudkip")),
    ("sinnoh", "Sinnoh (Gen 4)", "4️⃣", ("Turtwig", "Chimchar", "Piplup")),
    ("unova", "Unova (Gen 5)", "5️⃣", ("Snivy", "Tepig", "Oshawott")),
    ("kalos", "Kalos (Gen 6)", "6️⃣", ("Chespin", "Fennekin", "Froakie")),
    ("alola", "Alola (Gen 7)", "7️⃣", ("Rowlet", "Litten", "Popplio")),
    ("galar", "Galar (Gen 8)", "8️⃣", ("Grookey", "Scorbunny", "Sobble")),
    ("paldea", "Paldea (Gen 9)", "9️⃣", ("Sprigatito", "Fuecoco", "Quaxly")),
    ("partner", "Partner Pokémon", "⭐", ("Pikachu", "Eevee")),
]
ALL_STARTERS = [name for _, _, _, names in REGIONS for name in names]


def can_choose(uid: int) -> bool:
    if uid not in USERS:
        return True
    user = users.ensure_user_record(uid)
    return not user.get("starter") and not user.get("pokemon")


def choose(uid: int, name: str) -> Optional[classes.Individual]:
    """Give the trainer their starter. Returns it, or None if they can't pick (any more)."""
    if name not in ALL_STARTERS or not can_choose(uid):
        return None
    species = classes.Species.load_index(name)
    mon = classes.Individual(species, level=STARTER_LEVEL)
    users.catch_pokemon(uid, mon, "pokeball", count_quest=False)
    user = users.ensure_user_record(uid)
    user["starter"] = species.name
    USERS[uid] = user
    USERS.save_item(uid)
    return mon


def region_embed(key: str) -> discord.Embed:
    _, label, emoji, names = next(r for r in REGIONS if r[0] == key)
    em = discord.Embed(title=f"{emoji} Choose your first partner: {label}", color=0xE12005, description=(
        "Pick the Pokémon you'll start your adventure with. **You can only choose once!**\n"
        "Use the menu to see the starters from every region."))
    for name in names:
        species = classes.Species.load_index(name)
        em.add_field(name=species.name, value=dex.type_badge(species.types))
    first = classes.Species.load_index(names[0])
    em.set_thumbnail(url=first.battle_sprite(False))
    em.set_footer(text=f"Starters join your party at level {STARTER_LEVEL}.")
    return em


class StarterView(ScopedView):
    def __init__(self, member, region: str = "kanto"):
        super().__init__(timeout=600)
        self.member = member
        self.region = region
        self.build()

    def build(self, picked: Optional[str] = None) -> None:
        self.clear_items()
        if picked:
            confirm = discord.ui.Button(label=f"Choose {picked}", emoji="✅", style=discord.ButtonStyle.success)
            confirm.callback = self._confirm(picked)
            back = discord.ui.Button(label="Back", style=discord.ButtonStyle.secondary)
            back.callback = self._back
            self.add_item(confirm)
            self.add_item(back)
            return
        select = discord.ui.Select(placeholder="🗺️ Region", row=0, options=[
            discord.SelectOption(label=label, value=key, emoji=emoji, default=key == self.region,
                                 description=", ".join(names)[:100])
            for key, label, emoji, names in REGIONS])
        select.callback = self._pick_region(select)
        self.add_item(select)
        for name in next(r[3] for r in REGIONS if r[0] == self.region):
            button = discord.ui.Button(label=name, style=discord.ButtonStyle.primary, row=1)
            button.callback = self._pick(name)
            self.add_item(button)

    async def check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.member.id:
            return True
        await interaction.response.send_message("Pick your own starter with `/starter`.", ephemeral=True)
        return False

    def _pick_region(self, select: discord.ui.Select):
        async def callback(interaction: discord.Interaction):
            self.region = select.values[0]
            self.build()
            await interaction.response.edit_message(embed=region_embed(self.region), view=self)
        return callback

    def _pick(self, name: str):
        async def callback(interaction: discord.Interaction):
            species = classes.Species.load_index(name)
            # Name, types and picture only: the full Pokédex entry unlocks once it's yours.
            em = discord.Embed(title=f"Choose {species.name}?", color=embeds._type_color(species.types),
                               description=dex.type_badge(species.types))
            em.set_image(url=species.naive_image(False))
            self.build(picked=name)
            await interaction.response.edit_message(embed=em, view=self)
        return callback

    async def _back(self, interaction: discord.Interaction):
        self.build()
        await interaction.response.edit_message(embed=region_embed(self.region), view=self)

    def _confirm(self, name: str):
        async def callback(interaction: discord.Interaction):
            mon = choose(interaction.user.id, name)
            self.stop()
            if mon is None:
                await interaction.response.edit_message(
                    content="You already have a Pokémon, so you can't pick a starter.", embed=None, view=None)
                return
            em = discord.Embed(title=f"You chose {mon.species.name}! 🎉", color=embeds._type_color(mon.species.types),
                               description=(f"**{mon.species.name}** (Lv {mon.level}, {mon.nature}) joined your party.\n\n"
                                            "Next: catch wild Pokémon with your Poké Balls, check your team with "
                                            "`/party view`, and challenge a friend with `/battle`."))
            em.set_thumbnail(url=mon.species.battle_sprite(mon.shiny))
            await interaction.response.edit_message(content=None, embed=em, view=None)
        return callback
