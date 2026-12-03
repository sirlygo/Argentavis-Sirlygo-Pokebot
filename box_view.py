"""
The interactive PC box: browse every Pokémon you own and move them in and out
of your party with menus and buttons.

Opened with /box (and the "Manage Party" button on /party view).
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import discord

import dex
import embeds
import users
from views import ScopedModal, ScopedView

PER_PAGE = 20
PARTY_SIZE = 6

# key -> (label, sort key). Entries are (collection number, Individual).
SORTS = {
    "caught": ("Order caught", lambda e: e[0]),
    "newest": ("Newest first", lambda e: -e[0]),
    "level": ("Highest level", lambda e: (-e[1].level, e[0])),
    "ivs": ("Best IVs", lambda e: (-e[1].iv_percent(), e[0])),
    "dex": ("Pokédex number", lambda e: (e[1].species.pokedex_number, e[0])),
    "name": ("Name A-Z", lambda e: (e[1].get_name().lower(), e[0])),
}


def matches(mon, search: str) -> bool:
    words = search.lower().split()
    if not words:
        return True
    text = " ".join([mon.get_name(), mon.species.name, *mon.types, "shiny" if mon.shiny else ""]).lower()
    return all(word in text for word in words)


class BoxView(ScopedView):
    def __init__(self, member, page: int = 1, sort: str = "caught", search: str = ""):
        super().__init__(timeout=900)
        self.member = member
        self.page = page
        self.sort = sort
        self.search = search
        self.selected: Optional[str] = None  # instance id
        self.note = ""
        self.refresh()

    # Data ------------------------------------------------------------------
    def _load(self) -> None:
        roster = users.roster_with_ids(self.member.id)
        self.numbered = [(number, mon) for number, (_, mon) in enumerate(roster, start=1)]
        self.party = users.get_party_members(self.member.id)
        self.entries = sorted((e for e in self.numbered if matches(e[1], self.search)), key=SORTS[self.sort][1])
        self.pages = max(1, (len(self.entries) + PER_PAGE - 1) // PER_PAGE)
        self.page = max(1, min(self.pages, self.page))
        self.shown = self.entries[(self.page - 1) * PER_PAGE: self.page * PER_PAGE]
        if self.selected and self._selected_entry() is None:
            self.selected = None

    def _selected_entry(self) -> Optional[Tuple[int, object]]:
        return next((e for e in self.numbered if e[1].instance_id == self.selected), None)

    def _party_slot(self, instance_id: str) -> Optional[int]:
        return next((i for i, m in enumerate(self.party, start=1) if m.instance_id == instance_id), None)

    # Rendering -------------------------------------------------------------
    def embed(self) -> discord.Embed:
        title = getattr(self.member, "display_name", None) or "Trainer"
        em = discord.Embed(title=f"{title}'s PC Box", color=0x5B6EE1)
        lines = []
        for number, mon in self.shown:
            slot = self._party_slot(mon.instance_id)
            marker = "▶" if mon.instance_id == self.selected else ("⭐" if slot else "•")
            text = f"{mon.display()} · IVs {mon.iv_percent():.0f}%"
            lines.append(f"{marker} `{number:>3}` " + (f"**{text}**" if mon.instance_id == self.selected else text))
        if not lines:
            lines.append("No Pokémon match that search." if self.search else "No Pokémon yet. Catch some wild ones!")
        header = f"{self.note}\n\n" if self.note else ""
        em.description = (header + "\n".join(lines))[:4096]

        party = []
        for slot in range(1, PARTY_SIZE + 1):
            mon = self.party[slot - 1] if slot <= len(self.party) else None
            party.append(f"**{slot}.** {mon.display()} — {dex.type_badge(mon.types)}" if mon else f"**{slot}.** *empty*")
        em.add_field(name="⭐ Party (slot 1 leads)", value="\n".join(party)[:1024], inline=False)

        entry = self._selected_entry()
        if entry:
            number, mon = entry
            em.add_field(name="▶ Selected", inline=False,
                         value=f"`{number}` {mon.display()} · {mon.nature} · IVs {mon.iv_percent():.0f}%\n"
                               "Pick a **party slot** below to put it there.")
        count = f"{len(self.entries)} of {len(self.numbered)}" if self.search else str(len(self.numbered))
        footer = f"Page {self.page}/{self.pages} · {count} Pokémon · {SORTS[self.sort][0]}"
        if self.search:
            footer += f" · search: {self.search}"
        em.set_footer(text=footer)
        return em

    def refresh(self) -> None:
        """Rebuild the menus and buttons from the current save."""
        self._load()
        self.clear_items()
        entry = self._selected_entry()
        slot = self._party_slot(self.selected) if entry else None

        if self.shown:
            options = []
            for number, mon in self.shown:
                in_slot = self._party_slot(mon.instance_id)
                detail = f"{' / '.join(mon.types)} · {mon.nature} · IVs {mon.iv_percent():.0f}%"
                if in_slot:
                    detail = f"In party slot {in_slot} · {detail}"
                options.append(discord.SelectOption(
                    label=f"{number}. {mon.display()}"[:100], description=detail[:100], value=mon.instance_id,
                    emoji="⭐" if in_slot else None, default=mon.instance_id == self.selected))
            self._select("🔍 Pick a Pokémon from this page", options, 0, self._pick)

        slots = []
        for number in range(1, PARTY_SIZE + 1):
            mon = self.party[number - 1] if number <= len(self.party) else None
            slots.append(discord.SelectOption(
                label=f"Slot {number}: {mon.display() if mon else 'empty'}"[:100], value=str(number)))
        self._select("🔁 Put the selected Pokémon in a party slot" if entry else "🔁 Pick a Pokémon first",
                     slots, 1, self._place, disabled=entry is None)

        self._select("↕️ Sort", [discord.SelectOption(label=label, value=key, default=key == self.sort)
                                for key, (label, _) in SORTS.items()], 2, self._sort)

        self._button("◀", 3, self._previous, disabled=self.page <= 1)
        self._button("▶", 3, self._next, disabled=self.page >= self.pages)
        self._button("🔎 Search", 3, self._open_search)
        if self.search:
            self._button("✖ Clear search", 3, self._clear_search)

        full = len(self.party) >= PARTY_SIZE
        self._button("Add to party", 4, self._add, discord.ButtonStyle.success,
                     disabled=entry is None or slot is not None or full)
        self._button("Remove", 4, self._remove, discord.ButtonStyle.danger, disabled=slot is None)
        self._button("Make leader", 4, self._lead, discord.ButtonStyle.primary,
                     disabled=entry is None or slot == 1)
        self._button("Summary", 4, self._summary, disabled=entry is None)

    def _select(self, placeholder: str, options: List[discord.SelectOption], row: int, callback,
                disabled: bool = False) -> None:
        select = discord.ui.Select(placeholder=placeholder, options=options, row=row, disabled=disabled)

        async def run(interaction: discord.Interaction):
            await callback(interaction, select.values[0])

        select.callback = run
        self.add_item(select)

    def _button(self, label: str, row: int, callback, style=discord.ButtonStyle.secondary,
                disabled: bool = False) -> None:
        button = discord.ui.Button(label=label, style=style, row=row, disabled=disabled)
        button.callback = callback
        self.add_item(button)

    async def check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.member.id:
            return True
        await interaction.response.send_message("That's not your box. Open yours with `/box`.", ephemeral=True)
        return False

    async def redraw(self, interaction: discord.Interaction, note: str = "") -> None:
        self.note = note
        self.refresh()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    # Actions ---------------------------------------------------------------
    async def _pick(self, interaction, value: str):
        self.selected = value
        await self.redraw(interaction)

    async def _place(self, interaction, value: str):
        ok, message = users.set_party_slot(self.member.id, self.selected, int(value))
        await self.redraw(interaction, ("✅ " if ok else "❌ ") + message)

    async def _sort(self, interaction, value: str):
        self.sort, self.page = value, 1
        await self.redraw(interaction)

    async def _previous(self, interaction):
        self.page -= 1
        await self.redraw(interaction)

    async def _next(self, interaction):
        self.page += 1
        await self.redraw(interaction)

    async def _open_search(self, interaction):
        await interaction.response.send_modal(SearchModal(self))

    async def _clear_search(self, interaction):
        self.search, self.page = "", 1
        await self.redraw(interaction)

    async def _add(self, interaction):
        await self._place(interaction, str(min(len(self.party) + 1, PARTY_SIZE)))

    async def _lead(self, interaction):
        await self._place(interaction, "1")

    async def _remove(self, interaction):
        slot = self._party_slot(self.selected)
        if slot is None:
            await self.redraw(interaction, "❌ That Pokémon isn't in your party.")
            return
        ok, message = users.remove_party_member(self.member.id, self.selected)
        await self.redraw(interaction, ("✅ " if ok else "❌ ") + message)

    async def _summary(self, interaction):
        entry = self._selected_entry()
        if entry is None:
            await self.redraw(interaction, "❌ Pick a Pokémon first.")
            return
        await interaction.response.send_message(embed=embeds.pokemon_summary(entry[1]), ephemeral=True)


class SearchModal(ScopedModal, title="Search your box"):
    def __init__(self, view: BoxView):
        super().__init__(timeout=300)
        self.view = view
        self.query = discord.ui.TextInput(label="Name, type or shiny", default=view.search,
                                          placeholder="e.g. char, water, shiny dragon", required=False,
                                          max_length=40)
        self.add_item(self.query)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        self.view.search, self.view.page = self.query.value.strip(), 1
        await self.view.redraw(interaction)


class PartyShortcut(ScopedView):
    """The "Manage Party" button under /party view."""

    def __init__(self, member):
        super().__init__(timeout=900)
        self.member = member

    @discord.ui.button(label="Manage Party", emoji="🔁", style=discord.ButtonStyle.primary)
    async def manage(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.member.id:
            await interaction.response.send_message("That's not your party. Open yours with `/box`.", ephemeral=True)
            return
        view = BoxView(interaction.user)
        await interaction.response.send_message(embed=view.embed(), view=view, ephemeral=True)
