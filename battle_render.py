"""
Draws the battle scene as an image: both active Pokémon on their platforms,
with name, level, HP bar, status, party and Mega/Tera markers.

The player (side 0) stands bottom-left facing right; the opponent (side 1) is
top-right. render() is blocking Pillow work, so call it from a thread.
"""
from __future__ import annotations

import hashlib
import io
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter

import dex_render
from dex_render import _fit, _rgb, font
from embeds import TYPE_COLORS

WIDTH, HEIGHT = 960, 540
SKIES = {
    None: ((122, 183, 232), (206, 233, 247)),
    "sun": ((247, 165, 82), (253, 222, 160)),
    "rain": ((86, 104, 130), (156, 172, 190)),
    "sand": ((196, 160, 104), (232, 208, 160)),
    "snow": ((182, 200, 218), (236, 242, 248)),
}
GROUND = {
    "wild": ((116, 178, 92), (78, 140, 64)),
    "gym": ((206, 146, 84), (160, 104, 56)),
    "elite4": ((122, 92, 160), (84, 60, 118)),
    "ranked": ((112, 120, 140), (74, 82, 100)),
}
STATUS_COLORS = {"brn": (232, 104, 48), "par": (232, 196, 40), "psn": (162, 72, 182), "tox": (124, 48, 150),
                 "slp": (140, 140, 150), "frz": (100, 196, 232)}
STATUS_TEXT = {"brn": "BRN", "par": "PAR", "psn": "PSN", "tox": "TOX", "slp": "SLP", "frz": "FRZ"}
INK = (30, 32, 38)
PANEL = (250, 250, 246)


def _gradient(size: Tuple[int, int], top, bottom) -> Image.Image:
    w, h = size
    img = Image.new("RGB", size, top)
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        draw.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return img


def _background(weather: Optional[str], mode: str) -> Image.Image:
    sky = SKIES.get(weather, SKIES[None])
    img = _gradient((WIDTH, HEIGHT), *sky)
    ground = GROUND.get(mode, GROUND["wild"] if mode == "wild" else ((126, 186, 110), (88, 150, 80)))
    horizon = 300
    img.paste(_gradient((WIDTH, HEIGHT - horizon), *ground), (0, horizon))
    draw = ImageDraw.Draw(img, "RGBA")
    if weather == "rain":
        for x in range(-200, WIDTH, 26):
            for y in range(0, HEIGHT, 70):
                draw.line([(x + y // 3, y), (x + y // 3 + 10, y + 28)], fill=(220, 230, 255, 110), width=2)
    elif weather == "snow":
        for i in range(90):
            x, y = (i * 97) % WIDTH, (i * 53) % HEIGHT
            draw.ellipse([x, y, x + 6, y + 6], fill=(255, 255, 255, 170))
    elif weather == "sand":
        draw.rectangle([0, 0, WIDTH, HEIGHT], fill=(210, 170, 110, 60))
    elif weather == "sun":
        draw.ellipse([WIDTH - 170, -90, WIDTH + 40, 120], fill=(255, 246, 200, 150))
    return img


def _platform(img: Image.Image, cx: int, cy: int, rx: int, ry: int) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.ellipse([cx - rx, cy - ry + 8, cx + rx, cy + ry + 8], fill=(0, 0, 0, 60))
    draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(255, 255, 255, 46), outline=(255, 255, 255, 120), width=3)
    draw.ellipse([cx - rx * 0.6, cy - ry * 0.55, cx + rx * 0.6, cy + ry * 0.55], outline=(255, 255, 255, 60), width=2)
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(1)))


_SPRITE_DATA: Dict[str, bytes] = {}


@lru_cache(maxsize=64)
def _scaled(digest: str, size: int, flip: bool) -> Optional[Image.Image]:
    try:
        sprite = Image.open(io.BytesIO(_SPRITE_DATA[digest])).convert("RGBA")
    except Exception:  # a broken download shouldn't break the battle
        return None
    bbox = sprite.getbbox()
    if bbox:
        sprite = sprite.crop(bbox)
    scale = size / max(sprite.size)
    sprite = sprite.resize((max(1, int(sprite.width * scale)), max(1, int(sprite.height * scale))), Image.LANCZOS)
    if flip:
        sprite = sprite.transpose(Image.FLIP_LEFT_RIGHT)
    return sprite


def _sprite(img: Image.Image, data: Optional[bytes], center_x: int, feet_y: int, size: int,
            flip: bool, fainted: bool, label: str) -> None:
    sprite = None
    if data:
        digest = hashlib.sha1(data).hexdigest()
        if len(_SPRITE_DATA) > 256:
            _SPRITE_DATA.clear()
            _scaled.cache_clear()
        _SPRITE_DATA[digest] = data
        sprite = _scaled(digest, size, flip)
    if sprite is None:
        # Placeholder: a Poké Ball with the name under it
        draw = ImageDraw.Draw(img)
        r = size // 4
        cy = feet_y - r - 10
        draw.pieslice([center_x - r, cy - r, center_x + r, cy + r], 180, 360, fill=(220, 40, 50))
        draw.pieslice([center_x - r, cy - r, center_x + r, cy + r], 0, 180, fill=(245, 245, 245))
        draw.line([center_x - r, cy, center_x + r, cy], fill=INK, width=5)
        draw.ellipse([center_x - r, cy - r, center_x + r, cy + r], outline=INK, width=5)
        draw.ellipse([center_x - 12, cy - 12, center_x + 12, cy + 12], fill=(245, 245, 245), outline=INK, width=5)
        text, face = _fit(draw, label.replace("✨", "").strip(), size, 22)
        draw.text((center_x, feet_y + 4), text, font=face, fill=INK, anchor="mt")
        return
    if fainted:
        alpha = sprite.getchannel("A").point(lambda a: a * 0.35)
        sprite = sprite.convert("LA").convert("RGBA")
        sprite.putalpha(alpha)
    img.paste(sprite, (center_x - sprite.width // 2, feet_y - sprite.height), sprite)


def _star(draw, cx: float, cy: float, r: float) -> None:
    import math
    points = []
    for i in range(10):
        radius = r if i % 2 == 0 else r * 0.45
        angle = -math.pi / 2 + i * math.pi / 5
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    draw.polygon(points, fill=(246, 196, 40), outline=(170, 120, 10))


def _chip(draw, x: int, y: int, text: str, color, size: int = 16) -> int:
    face = font(size, True)
    w = int(draw.textlength(text, font=face)) + 16
    draw.rounded_rectangle([x, y, x + w, y + size + 10], radius=8, fill=color)
    draw.text((x + w // 2, y + (size + 10) // 2), text, font=face, fill=(255, 255, 255), anchor="mm")
    return x + w + 6


def _info_box(img: Image.Image, box: Tuple[int, int, int, int], info: dict) -> None:
    x0, y0, x1, y1 = box
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle([x0 + 4, y0 + 6, x1 + 4, y1 + 6], radius=18, fill=(0, 0, 0, 60))
    d.rounded_rectangle(box, radius=18, fill=PANEL + (238,), outline=(60, 64, 72, 255), width=3)
    img.paste(layer, (0, 0), layer)
    draw = ImageDraw.Draw(img)
    pad = 18
    name, face = _fit(draw, info["name"], x1 - x0 - 2 * pad - 120, 28)
    draw.text((x0 + pad, y0 + 12), name, font=face, fill=INK)
    if info.get("shiny"):
        sx = x0 + pad + draw.textlength(name, font=face) + 8
        _star(draw, sx + 11, y0 + 29, 11)
    draw.text((x1 - pad, y0 + 16), f"Lv{info['level']}", font=font(22, True), fill=INK, anchor="ra")

    # HP bar
    bar_y = y0 + 54
    bar_x0, bar_x1 = x0 + pad + 40, x1 - pad
    draw.text((x0 + pad, bar_y - 3), "HP", font=font(18, True), fill=(230, 150, 40))
    draw.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 16], radius=8, fill=(70, 72, 80))
    frac = max(0.0, min(1.0, info["hp"] / max(1, info["max_hp"])))
    if frac > 0:
        color = (88, 208, 120) if frac > 0.5 else (240, 196, 48) if frac > 0.2 else (232, 72, 64)
        width = max(16, int((bar_x1 - bar_x0) * frac))
        draw.rounded_rectangle([bar_x0, bar_y, bar_x0 + width, bar_y + 16], radius=8, fill=color)
    draw.text((x1 - pad, bar_y + 22), f"{info['hp']}/{info['max_hp']}", font=font(20, True), fill=INK, anchor="ra")

    # Chips: status, mega, tera, party
    chips = []
    if info.get("status"):
        chips.append((STATUS_TEXT.get(info["status"], info["status"].upper()),
                      STATUS_COLORS.get(info["status"], (120, 120, 120))))
    if info.get("mega"):
        chips.append((info["mega"], (204, 60, 160)))
    if info.get("tera"):
        chips.append((f"TERA {info['tera'].upper()}", _rgb(TYPE_COLORS.get(info["tera"], 0x888888))))
    cx = x0 + pad
    size = 16 if len(chips) < 3 else 13
    for text, color in chips:
        cx = _chip(draw, cx, bar_y + 24, text, color, size)
    balls = info.get("party", [])
    bx = x0 + pad
    by = y1 - 22
    for alive in balls:
        fill = (232, 64, 64) if alive else (150, 150, 156)
        draw.ellipse([bx, by - 7, bx + 14, by + 7], fill=fill, outline=INK, width=2)
        draw.line([bx, by, bx + 14, by], fill=INK, width=2)
        bx += 20


def mon_info(mon, party: List[bool]) -> dict:
    forme = mon.form.data.get("forme", "") if getattr(mon, "form", None) is not None else ""
    return {
        "name": mon.individual.get_name(),
        "shiny": mon.individual.shiny,
        "level": mon.level, "hp": max(0, mon.hp), "max_hp": mon.max_hp, "status": mon.status,
        "mega": ("PRIMAL" if forme == "Primal" else "MEGA") if forme else None,
        "tera": mon.tera_type if getattr(mon, "terastallized", False) else None,
        "party": party,
    }


@lru_cache(maxsize=32)
def _scene(weather: Optional[str], mode: str) -> Image.Image:
    img = _background(weather, mode).convert("RGBA")
    _platform(img, 700, 268, 170, 40)
    _platform(img, 250, 470, 210, 50)
    return img


def render(sides: List[dict], sprites: List[Optional[bytes]], weather: Optional[str], mode: str,
           caption: str = "") -> bytes:
    """sides: two mon_info() dicts (player first). sprites: PNG bytes or None for each."""
    img = _scene(weather, mode).copy()
    _sprite(img, sprites[1], 700, 280, 230, False, sides[1]["hp"] <= 0, sides[1]["name"])
    _sprite(img, sprites[0], 250, 488, 290, True, sides[0]["hp"] <= 0, sides[0]["name"])
    _info_box(img, (24, 24, 444, 164), sides[1])
    _info_box(img, (WIDTH - 444, HEIGHT - 168, WIDTH - 24, HEIGHT - 28), sides[0])
    if caption:
        draw = ImageDraw.Draw(img, "RGBA")
        text, face = _fit(draw, caption, 400, 20)
        w = draw.textlength(text, font=face)
        draw.rounded_rectangle([WIDTH - w - 52, 24, WIDTH - 24, 58], radius=12, fill=(0, 0, 0, 120))
        draw.text((WIDTH - 38, 41), text, font=face, fill=(255, 255, 255), anchor="rm")
    out = io.BytesIO()
    img.convert("RGB").save(out, "PNG", compress_level=3)
    return out.getvalue()
