"""
Draws the Pokédex device as an image: red casing, blue lens, a sprite screen on
the left and a data screen on the right.

Everything here is blocking drawing work; call it from a thread.
"""
from __future__ import annotations

import io
from functools import lru_cache
from typing import Dict, List, Optional

from PIL import Image, ImageDraw, ImageFont

import dex
from embeds import TYPE_COLORS

WIDTH, HEIGHT = 1000, 640
PAGES = ("info", "stats", "evolution", "types")

RED, RED_DARK, RED_LIGHT = (206, 36, 44), (128, 16, 24), (238, 90, 96)
INK = (24, 26, 30)
BEZEL = (214, 217, 222)
SCREEN = (18, 46, 40)
GRID = (28, 64, 55)
GREEN = (150, 255, 190)
DIM = (96, 170, 130)
WHITE = (245, 250, 247)

FONT_NAMES = {
    False: ("bahnschrift.ttf", "segoeui.ttf", "DejaVuSans.ttf", "arial.ttf"),
    True: ("segoeuib.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"),
    "symbol": ("seguisym.ttf", "segoeui.ttf", "DejaVuSans.ttf"),
}


@lru_cache(maxsize=64)
def font(size: int, bold=False):
    for name in FONT_NAMES[bold]:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _rgb(value: int):
    return (value >> 16) & 255, (value >> 8) & 255, value & 255


def _fit(draw, text: str, max_width: int, size: int, bold=True, smallest: int = 14):
    """The largest font up to `size` that fits, trimming the text if even that is too wide."""
    while size > smallest and draw.textlength(text, font=font(size, bold)) > max_width:
        size -= 2
    face = font(size, bold)
    if draw.textlength(text, font=face) > max_width:
        while text and draw.textlength(text + "…", font=face) > max_width:
            text = text[:-1]
        text += "…"
    return text, face


def _wrap(draw, text: str, face, width: int, max_lines: int) -> List[str]:
    lines: List[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=face) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,") + "…"
    return lines


def _chip(draw, x: int, y: int, name: str, width: int = 112, height: int = 30) -> None:
    color = _rgb(TYPE_COLORS.get(name, 0x777777))
    draw.rounded_rectangle((x, y, x + width, y + height), radius=height // 2, fill=color, outline=WHITE, width=2)
    face = font(height - 13, True)
    draw.text((x + width / 2, y + height / 2), name.upper(), font=face, fill=WHITE, anchor="mm",
              stroke_width=2, stroke_fill=INK)


def _screen(draw, box) -> None:
    x0, y0, x1, y1 = box
    draw.rounded_rectangle(box, radius=14, fill=SCREEN, outline=INK, width=5)
    for y in range(y0 + 10, y1 - 6, 8):
        draw.line((x0 + 8, y, x1 - 8, y), fill=GRID, width=1)


def _paste_sprite(image, sprite: Optional[bytes], box) -> None:
    x0, y0, x1, y1 = box
    draw = ImageDraw.Draw(image)
    picture = None
    if sprite:
        try:
            picture = Image.open(io.BytesIO(sprite)).convert("RGBA")
        except (OSError, ValueError, Image.DecompressionBombError):
            picture = None
    if picture is None:
        draw.text(((x0 + x1) / 2, (y0 + y1) / 2), "NO IMAGE", font=font(22, True), fill=DIM, anchor="mm")
        return
    bounds = picture.getbbox()
    if bounds:
        picture = picture.crop(bounds)
    scale = min((x1 - x0) / picture.width, (y1 - y0) / picture.height)
    picture = picture.resize((max(1, int(picture.width * scale)), max(1, int(picture.height * scale))),
                             Image.LANCZOS)
    image.paste(picture, (x0 + (x1 - x0 - picture.width) // 2, y0 + (y1 - y0 - picture.height) // 2), picture)


def _ball(draw, x: int, y: int, r: int, caught: bool) -> None:
    box = (x - r, y - r, x + r, y + r)
    if caught:
        draw.pieslice(box, 180, 360, fill=RED)
        draw.pieslice(box, 0, 180, fill=WHITE)
    draw.ellipse(box, outline=WHITE if not caught else INK, width=2)
    draw.line((x - r, y, x + r, y), fill=WHITE if not caught else INK, width=2)
    draw.ellipse((x - r // 3, y - r // 3, x + r // 3, y + r // 3), fill=WHITE, outline=INK)


def _casing():
    image = Image.new("RGB", (WIDTH, HEIGHT), RED_DARK)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((6, 6, WIDTH - 7, HEIGHT - 7), radius=30, fill=RED, outline=INK, width=4)
    # Top ridge, stepping down like the classic device.
    ridge = [(8, 108), (330, 108), (390, 62), (WIDTH - 8, 62)]
    draw.line(ridge, fill=RED_DARK, width=7, joint="curve")
    draw.line([(x, y + 6) for x, y in ridge], fill=RED_LIGHT, width=2, joint="curve")
    # Big blue lens and the three little lights.
    draw.ellipse((26, 18, 106, 98), fill=BEZEL, outline=INK, width=4)
    draw.ellipse((36, 28, 96, 88), fill=(40, 160, 235), outline=(14, 70, 120), width=4)
    draw.ellipse((46, 36, 66, 56), fill=(185, 232, 255))
    for i, color in enumerate(((255, 70, 70), (255, 214, 50), (70, 214, 100))):
        x = 128 + i * 38
        draw.ellipse((x, 26, x + 24, 50), fill=color, outline=INK, width=3)
        draw.ellipse((x + 6, 31, x + 12, 37), fill=WHITE)
    draw.text((WIDTH - 32, 36), "POKÉDEX", font=font(30, True), fill=WHITE, anchor="rm",
              stroke_width=2, stroke_fill=INK)
    return image, draw


def _left_panel(draw) -> None:
    draw.polygon([(26, 128), (414, 128), (414, 556), (74, 556), (26, 508)], fill=BEZEL, outline=INK, width=4)
    for x in (196, 232):
        draw.ellipse((x, 138, x + 12, 150), fill=RED, outline=INK, width=2)
    draw.ellipse((84, 520, 112, 548), fill=RED, outline=INK, width=3)
    for i in range(4):
        draw.line((320, 520 + i * 9, 394, 520 + i * 9), fill=INK, width=4)
    _screen(draw, (48, 160, 392, 506))


def _controls(draw) -> None:
    """The d-pad and buttons along the bottom edge (decoration)."""
    for i, color in enumerate(((60, 190, 90), (240, 150, 40))):
        x = 150 + i * 86
        draw.rounded_rectangle((x, 580, x + 66, 596), radius=8, fill=color, outline=INK, width=3)
    draw.ellipse((42, 568, 92, 618), fill=INK, outline=(70, 72, 78), width=3)
    draw.rectangle((348, 576, 368, 612), fill=INK)
    draw.rectangle((340, 584, 376, 604), fill=INK)


def _tabs(draw, page: str) -> None:
    x = 446
    for name in PAGES:
        active = name == page
        draw.rounded_rectangle((x, 574, x + 122, 612), radius=9, fill=(60, 140, 230) if active else (40, 74, 124),
                               outline=WHITE if active else INK, width=3)
        draw.text((x + 61, 593), name.upper() if name != "evolution" else "EVOLVE", font=font(17, True),
                  fill=WHITE, anchor="mm")
        x += 132


# Right-hand screen pages -----------------------------------------------------
def _page_info(draw, entry: dict) -> None:
    draw.text((466, 144), entry["genus"] or "Pokémon", font=font(26, True), fill=GREEN)
    y = 188
    for i, name in enumerate(entry["types"]):
        _chip(draw, 466 + i * 126, y, name)
    if entry["status"] != "Normal":
        draw.text((952, y + 15), entry["status"].upper(), font=font(18, True), fill=(255, 220, 90), anchor="rm")
    y = 240
    for label, value, x in (("HEIGHT", entry["height"], 466), ("WEIGHT", entry["weight"], 630),
                            ("GENERATION", entry["generation"], 800)):
        draw.text((x, y), label, font=font(15, True), fill=DIM)
        draw.text((x, y + 20), value, font=font(24), fill=WHITE)
    draw.line((466, 298, 952, 298), fill=DIM, width=2)
    face = font(22)
    flavor = entry["flavor"] or "No Pokédex data has been recorded for this form."
    for i, line in enumerate(_wrap(draw, flavor, face, 486, 5)):
        draw.text((466, 310 + i * 29), line, font=face, fill=WHITE)
    draw.line((466, 462, 952, 462), fill=DIM, width=2)
    for i, (label, value) in enumerate((("ABILITIES", entry["abilities"]), ("GENDER", entry["gender"]),
                                        ("CATCH RATE", entry["catch"]))):
        y = 470 + i * 24
        draw.text((466, y + 9), label, font=font(15, True), fill=DIM, anchor="lm")
        text, face = _fit(draw, value, 360, 18, bold="symbol")
        draw.text((588, y + 9), text, font=face, fill=WHITE, anchor="lm")


def _page_stats(draw, entry: dict) -> None:
    draw.text((466, 144), "BASE STATS", font=font(26, True), fill=GREEN)
    draw.text((952, 160), f"TOTAL {sum(entry['stats'].values())}", font=font(22, True), fill=WHITE, anchor="rm")
    for i, key in enumerate(dex.STAT_ORDER):
        value = entry["stats"][key]
        y = 190 + i * 40
        draw.text((466, y + 12), dex.STAT_NAMES[key], font=font(19, True), fill=WHITE, anchor="lm")
        draw.text((626, y + 12), str(value), font=font(20, True), fill=GREEN, anchor="rm")
        draw.rounded_rectangle((640, y + 3, 950, y + 21), radius=9, fill=(8, 24, 20), outline=DIM)
        color = (235, 80, 70) if value < 60 else (240, 190, 50) if value < 90 else (80, 220, 110) if value < 120 else (70, 190, 255)
        length = max(18, int(310 * min(value, 200) / 200))
        draw.rounded_rectangle((640, y + 3, 640 + length, y + 21), radius=9, fill=color)
    draw.line((466, 436, 952, 436), fill=DIM, width=2)
    for i, (label, value) in enumerate((("EV YIELD", entry["ev"]), ("GROWTH", entry["growth"]),
                                        ("EGG GROUPS", entry["eggs"]), ("TIER", entry["tier"]))):
        y = 446 + i * 24
        draw.text((466, y + 9), label, font=font(15, True), fill=DIM, anchor="lm")
        text, face = _fit(draw, value, 360, 18, bold=False)
        draw.text((588, y + 9), text, font=face, fill=WHITE, anchor="lm")


def _short_method(method: str) -> str:
    if not method:
        return "Base form"
    method = method.replace("Level up with high friendship", "High friendship")
    return method[9:].capitalize() if method.startswith("Level up ") else method


def _page_evolution(image, draw, entry: dict, sprites: Dict[str, Optional[bytes]]) -> None:
    draw.text((466, 144), "EVOLUTION", font=font(26, True), fill=GREEN)
    chain = entry["chain"]
    if len(chain) == 1:
        draw.text((709, 340), "This Pokémon does not evolve.", font=font(24), fill=WHITE, anchor="mm")
        return
    shown = chain[:9]
    columns = 3 if len(shown) > 4 else 2
    rows = (len(shown) + columns - 1) // columns
    cell_w, cell_h = 496 // columns, min(172, 354 // rows)
    for i, stage in enumerate(shown):
        x = 461 + (i % columns) * cell_w
        y = 184 + (i // columns) * cell_h
        current = stage["id"] == entry["id"]
        draw.rounded_rectangle((x + 4, y + 3, x + cell_w - 4, y + cell_h - 3), radius=10, fill=(10, 30, 26),
                               outline=GREEN if current else GRID, width=3 if current else 2)
        text_h = 54
        known = stage.get("state", "caught") != "unseen"
        if known:
            _paste_sprite(image, sprites.get(stage["id"]), (x + 14, y + 7, x + cell_w - 14, y + cell_h - text_h - 4))
        else:
            draw.text((x + cell_w / 2, y + (cell_h - text_h) / 2), "?", font=font(48, True), fill=DIM, anchor="mm")
        name, face = _fit(draw, stage["name"] if known else HIDDEN_NAME, cell_w - 20, 18)
        draw.text((x + cell_w / 2, y + cell_h - 44), name, font=face, fill=WHITE, anchor="mm")
        face = font(13)
        for n, line in enumerate(_wrap(draw, _short_method(stage["method"]), face, cell_w - 18, 2)):
            draw.text((x + cell_w / 2, y + cell_h - 26 + n * 14), line, font=face, fill=GREEN, anchor="mm")
    if len(chain) > len(shown):
        draw.text((952, 160), f"+{len(chain) - len(shown)} more", font=font(18), fill=DIM, anchor="rm")


def _page_types(draw, entry: dict) -> None:
    draw.text((466, 144), "TYPE DEFENSES", font=font(26, True), fill=GREEN)
    groups = entry["matchups"]
    y = 190
    any_row = False
    for mult, label in ((4, "4× WEAK"), (2, "2× WEAK"), (0.5, "½ RESIST"), (0.25, "¼ RESIST"), (0, "IMMUNE")):
        names = sorted(groups.get(mult, []))
        if not names:
            continue
        any_row = True
        draw.text((466, y + 14), label, font=font(17, True), fill=(255, 140, 120) if mult > 1 else GREEN, anchor="lm")
        for i, name in enumerate(names):
            _chip(draw, 576 + (i % 4) * 95, y + (i // 4) * 33, name, width=90, height=28)
        y += ((len(names) - 1) // 4 + 1) * 33 + 14
    if not any_row:
        draw.text((709, 340), "No notable matchups.", font=font(24), fill=WHITE, anchor="mm")


HIDDEN_NAME = "?????"


def _page_locked(draw, entry: dict) -> None:
    """The data screen before the Pokémon is caught: types if it's been seen, nothing if not."""
    if entry["state"] == "unseen":
        draw.text((709, 300), "NO DATA", font=font(40, True), fill=DIM, anchor="mm")
        draw.text((709, 360), "You haven't come across this Pokémon yet.", font=font(22), fill=WHITE, anchor="mm")
        draw.text((709, 392), "Battle or try to catch wild Pokémon to find it!", font=font(19), fill=DIM, anchor="mm")
        return
    draw.text((466, 144), "SEEN", font=font(26, True), fill=GREEN)
    for i, name in enumerate(entry["types"]):
        _chip(draw, 466 + i * 126, 188, name)
    draw.text((709, 330), "🔒", font=font(46, "symbol"), fill=WHITE, anchor="mm")
    draw.text((709, 392), f"Catch {entry['name']} to unlock", font=font(24, True), fill=WHITE, anchor="mm")
    draw.text((709, 424), "its stats, abilities, evolutions and Pokédex entry.", font=font(19), fill=DIM, anchor="mm")


def render_entry(entry: dict, page: str, sprites: Dict[str, Optional[bytes]]) -> bytes:
    """PNG of one Pokédex screen. `sprites` maps species id to downloaded PNG bytes."""
    image, draw = _casing()
    _left_panel(draw)
    _controls(draw)
    unseen = entry["state"] == "unseen"
    if unseen:
        draw.text((220, 328), "?", font=font(150, True), fill=DIM, anchor="mm")
    else:
        _paste_sprite(image, sprites.get(entry["id"]), (66, 216, 374, 440))
    draw.rectangle((56, 446, 384, 498), fill=(8, 24, 20))
    draw.text((66, 472), f"#{entry['number']:04d}", font=font(21, True), fill=GREEN, anchor="lm")
    name, face = _fit(draw, HIDDEN_NAME if unseen else entry["name"], 214, 28)
    draw.text((146, 472), name, font=face, fill=WHITE, anchor="lm")
    _ball(draw, 369, 183, 13, entry["state"] == "caught")
    state = {"caught": "CAUGHT", "seen": "SEEN"}.get(entry["state"], "NOT SEEN")
    draw.text((66, 183), state, font=font(15, True), fill=GREEN, anchor="lm")
    if entry["shiny"] and not unseen:
        draw.text((66, 204), "★ SHINY", font=font(15, "symbol"), fill=(255, 220, 90), anchor="lm")

    _screen(draw, (446, 128, 974, 556))
    if entry["state"] != "caught":
        _page_locked(draw, entry)
        return _png(image)
    if page == "stats":
        _page_stats(draw, entry)
    elif page == "evolution":
        _page_evolution(image, draw, entry, sprites)
    elif page == "types":
        _page_types(draw, entry)
    else:
        _page_info(draw, entry)
    _tabs(draw, page)
    return _png(image)


def render_progress(progress: dict) -> bytes:
    """PNG of a trainer's overall Pokédex progress."""
    image, draw = _casing()
    _left_panel(draw)
    _controls(draw)
    caught, seen, total = progress["caught"], progress["seen"], progress["total"]
    name, face = _fit(draw, progress["trainer"], 300, 28)
    draw.text((220, 200), name, font=face, fill=WHITE, anchor="mm")
    box = (110, 232, 330, 452)
    draw.arc(box, 0, 360, fill=GRID, width=22)
    if caught:
        draw.arc(box, -90, -90 + max(4, 360 * caught / total), fill=GREEN, width=22)
    draw.text((220, 328), f"{caught / total * 100:.1f}%", font=font(40, True), fill=WHITE, anchor="mm")
    draw.text((220, 368), "COMPLETE", font=font(16, True), fill=DIM, anchor="mm")
    draw.text((220, 480), f"CAUGHT {caught}  ·  SEEN {seen}", font=font(19, True), fill=GREEN, anchor="mm")

    _screen(draw, (446, 128, 974, 556))
    draw.text((466, 144), "REGIONS", font=font(26, True), fill=GREEN)
    draw.text((952, 160), f"{total} total", font=font(18), fill=DIM, anchor="rm")
    for i, (gen, got, saw, size) in enumerate(progress["generations"]):
        y = 190 + i * 39
        draw.text((466, y + 12), f"GEN {gen}", font=font(18, True), fill=WHITE, anchor="lm")
        draw.rounded_rectangle((556, y + 3, 836, y + 21), radius=9, fill=(8, 24, 20), outline=DIM)
        for amount, color in ((saw, (60, 110, 90)), (got, GREEN)):
            if amount:
                draw.rounded_rectangle((556, y + 3, 556 + max(18, int(280 * amount / size)), y + 21),
                                       radius=9, fill=color)
        draw.text((952, y + 12), f"{got} / {size}", font=font(17), fill=WHITE, anchor="rm")
    draw.text((710, 593), "Open it below, or use /dex pokemon:", font=font(18, True), fill=WHITE, anchor="mm")
    return _png(image)


def _png(image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG", optimize=False, compress_level=6)
    return out.getvalue()
