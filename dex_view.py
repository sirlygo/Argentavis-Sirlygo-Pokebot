"""
The interactive /dex: sends the Pokédex device image with buttons to flip
between Pokémon, screens, forms and shiny colours.
"""
from __future__ import annotations

import asyncio
import io
import os
from typing import Dict, List, Optional

import aiohttp
import discord

import classes
import dex
import dex_render
import embeds
from views import ScopedView
from db import USERS

SPRITE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sprite_cache")
MAX_SPRITE_BYTES = 3_000_000


# Sprites -------------------------------------------------------------------
async def _download(url: str) -> Optional[bytes]:
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
            async with session.get(url) as response:
                if response.status != 200:
                    return None
                data = await response.content.read(MAX_SPRITE_BYTES + 1)
                while len(data) <= MAX_SPRITE_BYTES:
                    more = await response.content.read(MAX_SPRITE_BYTES + 1 - len(data))
                    if not more:
                        return data
                    data += more
                return None
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
        return None


async def sprite(species, shiny: bool) -> Optional[bytes]:
    """A species' picture, downloaded once and then kept on disk."""
    name = f"{int(species.data.get('sprite_id', species.pokedex_number))}{'-shiny' if shiny else ''}.png"
    path = os.path.join(SPRITE_DIR, name)
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        pass
    data = await _download(dex.sprite_url(species.data, shiny))
    if data:
        try:
            os.makedirs(SPRITE_DIR, exist_ok=True)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
        except OSError:
            pass
    return data


# Data ----------------------------------------------------------------------
def evolution_chain(species) -> List[dict]:
    root, seen = species, set()
    while root.prevo() and root.id not in seen:
        seen.add(root.id)
        root = root.prevo()
    chain: List[dict] = []
    visited = set()

    def walk(node, depth: int) -> None:
        if node.id in visited:
            return
        visited.add(node.id)
        chain.append({"id": node.id, "name": node.name, "method": node.evolution_method() if depth else "",
                      "species": node})
        for child in node.evolutions():
            walk(child, depth + 1)

    walk(root, 0)
    return chain


def forms_of(species) -> List:
    base = classes.Species.load_index(species.pokedex_number)
    if base is None:
        return [species]
    found = {base.id: base, species.id: species}
    for name in base.data.get("otherFormes", []):
        if "Gmax" in name or "Totem" in name:
            continue
        form = classes.Species.load_index(name)
        if form:
            found.setdefault(form.id, form)
    return list(found.values())


dex_state = embeds.dex_state  # "caught", "seen" or "unseen"


def entry_for(species, viewer_id: int, shiny: bool) -> dict:
    """What the device shows. Its renderer hides everything but the number for unseen Pokémon, and
    everything but name, picture and types until caught."""
    d = species.data
    abilities = [name + (" (Hidden)" if slot == "H" else "")
                 for slot, name in ((s, d.get("abilities", {}).get(s)) for s in ("0", "1", "H", "S")) if name]
    ev = d.get("ev_yield") or {}
    tier = d.get("tier") or "—"
    return {
        "id": species.id, "number": species.pokedex_number, "name": species.name, "genus": species.genus,
        "types": species.types, "status": species.status, "flavor": species.flavor,
        "height": f"{d.get('heightm', '?')} m", "weight": f"{d.get('weightkg', '?')} kg",
        "generation": str(species.generation), "abilities": ", ".join(abilities) or "—",
        "gender": embeds._gender_text(d),
        "catch": f"{species.catch_rate}  ({species.catch_rate / 255 * 100:.1f}% at full HP)",
        "stats": species.base_stats,
        "ev": ", ".join(f"{v} {dex.STAT_NAMES[k]}" for k, v in ev.items()) or "—",
        "growth": species.growth_rate.replace("-", " ").title(),
        "eggs": ", ".join(d.get("eggGroups", [])) or "—", "tier": tier,
        "chain": [dict(stage, state=dex_state(viewer_id, stage["species"].pokedex_number))
                  for stage in evolution_chain(species)],
        "matchups": dex.defensive_matchups(species.types),
        "state": dex_state(viewer_id, species.pokedex_number), "shiny": shiny,
    }


def progress_for(member) -> dict:
    user = USERS[member.id] if member.id in USERS else {}
    seen, caught = set(user.get("dex_seen", [])), set(user.get("dex_caught", []))
    generations = [(gen, sum(lo <= n <= hi for n in caught), sum(lo <= n <= hi for n in seen), hi - lo + 1)
                   for gen, (lo, hi) in dex.GENERATION_RANGES.items()]
    return {"trainer": getattr(member, "display_name", None) or "Trainer", "caught": len(caught),
            "seen": len(seen), "total": dex.MAX_DEX, "generations": generations}


# View ----------------------------------------------------------------------
class DexView(ScopedView):
    """species=None shows the trainer's progress screen."""

    def __init__(self, member, species=None, shiny: bool = False):
        super().__init__(timeout=840)  # edits stop working after Discord's 15 minute window
        self.member = member
        self.species = species
        self.shiny = shiny
        self.page = "info"
        self.origin: Optional[discord.Interaction] = None

    async def picture(self) -> bytes:
        if self.species is None:
            return await asyncio.to_thread(dex_render.render_progress, progress_for(self.member))
        entry = entry_for(self.species, self.member.id, self.shiny)
        wanted = {} if entry["state"] == "unseen" else {self.species.id: self.species}
        if self.page == "evolution" and entry["state"] == "caught":
            wanted.update({s["id"]: s["species"] for s in entry["chain"][:9] if s["state"] != "unseen"})
        pictures = await asyncio.gather(*(sprite(s, self.shiny) for s in wanted.values()))
        sprites: Dict[str, Optional[bytes]] = dict(zip(wanted, pictures))
        return await asyncio.to_thread(dex_render.render_entry, entry, self.page, sprites)

    async def message_parts(self):
        """Rebuild the controls and return (embed, file) for the current screen."""
        self.build()
        data = await self.picture()
        color = 0xCE242C if self.species is None or self._state() == "unseen" \
            else embeds._type_color(self.species.types)
        em = discord.Embed(color=color)
        em.set_image(url="attachment://pokedex.png")
        return em, discord.File(io.BytesIO(data), filename="pokedex.png")

    def build(self) -> None:
        self.clear_items()
        if self.species is None:
            self._button("Open Pokédex ▶", 0, self._open, discord.ButtonStyle.primary)
            return
        number = self.species.pokedex_number
        state = self._state()
        self._button(f"◀ #{(number - 2) % dex.MAX_DEX + 1:04d}", 0, self._previous)
        self._button(f"#{number % dex.MAX_DEX + 1:04d} ▶", 0, self._next)
        if state == "unseen":
            return  # nothing to look at yet
        self._button("✨ Shiny", 0, self._toggle_shiny,
                     discord.ButtonStyle.success if self.shiny else discord.ButtonStyle.secondary)
        if state != "caught":
            return  # the data pages, details and forms unlock once caught
        self._button("📄 All details", 0, self._details)
        for page, label in zip(dex_render.PAGES, ("Info", "Stats", "Evolution", "Types")):
            self._button(label, 1, self._page_setter(page),
                         discord.ButtonStyle.primary if page == self.page else discord.ButtonStyle.secondary)
        forms = forms_of(self.species)
        if len(forms) > 1:
            select = discord.ui.Select(placeholder="🧬 Forms", row=2, options=[
                discord.SelectOption(label=f.name[:100], value=f.id, default=f.id == self.species.id)
                for f in forms[:25]])

            async def choose(interaction: discord.Interaction):
                chosen = next((f for f in forms if f.id == select.values[0]), self.species)
                self.species = chosen
                await self.redraw(interaction)

            select.callback = choose
            self.add_item(select)

    def _state(self) -> str:
        return dex_state(self.member.id, self.species.pokedex_number)

    def _button(self, label: str, row: int, callback, style=discord.ButtonStyle.secondary) -> None:
        button = discord.ui.Button(label=label, style=style, row=row)
        button.callback = callback
        self.add_item(button)

    async def check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.member.id:
            return True
        await interaction.response.send_message("That's someone else's Pokédex. Open yours with `/dex`.",
                                                ephemeral=True)
        return False

    async def redraw(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        em, file = await self.message_parts()
        self.origin = interaction
        await interaction.edit_original_response(embed=em, attachments=[file], view=self)

    async def on_timeout(self) -> None:
        if self.origin is None:
            return
        try:
            await self.origin.edit_original_response(view=None)
        except discord.HTTPException:
            pass

    async def _step(self, interaction: discord.Interaction, delta: int) -> None:
        number = (self.species.pokedex_number - 1 + delta) % dex.MAX_DEX + 1
        self.species = classes.Species.load_index(number) or self.species
        if self._state() != "caught":
            self.page = "info"  # locked pages don't carry over
        await self.redraw(interaction)

    async def _previous(self, interaction):
        await self._step(interaction, -1)

    async def _next(self, interaction):
        await self._step(interaction, 1)

    async def _open(self, interaction):
        self.species = classes.Species.load_index(1)
        await self.redraw(interaction)

    async def _toggle_shiny(self, interaction):
        self.shiny = not self.shiny
        await self.redraw(interaction)

    def _page_setter(self, page: str):
        async def show(interaction: discord.Interaction):
            self.page = page
            await self.redraw(interaction)
        return show

    async def _details(self, interaction):
        em = embeds.pokedex(self.species, shiny=self.shiny, viewer_id=self.member.id)
        await interaction.response.send_message(embed=em, ephemeral=True)


async def open_dex(interaction: discord.Interaction, species=None, shiny: bool = False) -> None:
    """Answer a /dex command with the device image, or the text version if images can't be sent."""
    if not interaction.app_permissions.attach_files:
        em = (embeds.pokedex(species, shiny=shiny, viewer_id=interaction.user.id) if species
              else embeds.dex_progress(interaction.user))
        if len(em.fields) < 25:
            em.add_field(name="🖼️ Want the Pokédex screen?", inline=False,
                         value="Give Mew the **Attach Files** permission here.")
        await interaction.response.send_message(embed=em)
        return
    await interaction.response.defer(thinking=True)
    view = DexView(interaction.user, species, shiny)
    em, file = await view.message_parts()
    view.origin = interaction
    await interaction.followup.send(embed=em, file=file, view=view)
