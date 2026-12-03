"""
Build the bot's game data from Pokémon Showdown + PokeAPI.

    npm install @pkmn/dex
    node tools/export_showdown.js > /tmp/showdown.json
    python3 tools/build_data.py /tmp/showdown.json [pokeapi_csv_dir]

If pokeapi_csv_dir is omitted the PokeAPI CSV dumps are downloaded from GitHub.

Showdown supplies battle data (base stats, typings, abilities, moves, learnsets,
type chart, natures, tiers, evolutions). PokeAPI supplies the "real Pokédex"
data Showdown doesn't have (flavor text, category/genus, catch rate, growth
rate, base friendship, base experience, EV yield, legendary flags, sprites).

Outputs (all in data/): species.json, moves.json, abilities.json,
natures.json, typechart.json, learnsets.json
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import urllib.request
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
POKEAPI_URL = "https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/{}.csv"
ENGLISH = "9"

GROWTH_RATES = {
    "1": "slow",
    "2": "medium-fast",
    "3": "fast",
    "4": "medium-slow",
    "5": "erratic",
    "6": "fluctuating",
}
STAT_IDS = {"1": "hp", "2": "atk", "3": "def", "4": "spa", "5": "spd", "6": "spe"}


def read_csv(name: str, csv_dir: str | None):
    if csv_dir:
        with open(os.path.join(csv_dir, f"{name}.csv"), encoding="utf-8") as f:
            return list(csv.DictReader(f))
    with urllib.request.urlopen(POKEAPI_URL.format(name)) as resp:
        return list(csv.DictReader(io.StringIO(resp.read().decode("utf-8"))))


def clean_text(text: str) -> str:
    text = text.replace("\f", " ").replace("\n", " ").replace("­", "")
    text = text.replace("POKéMON", "Pokémon").replace("POKé BALL", "Poké Ball")
    return re.sub(r"\s+", " ", text).strip()


def slug(name: str) -> str:
    s = name.lower().replace("♀", "-f").replace("♂", "-m").replace("é", "e")
    s = s.replace("'", "").replace(".", "").replace(":", "").replace(" ", "-")
    return re.sub(r"-+", "-", s).strip("-")


def level_up_learnset(raw: dict, valid_moves: set) -> dict:
    """Turn a Showdown learnset into {levelup: [[lvl, move]], other: [move]}."""
    best_gen = 0
    for sources in raw.values():
        for src in sources:
            m = re.match(r"^(\d)L(\d+)$", src)
            if m:
                best_gen = max(best_gen, int(m.group(1)))
    levelup: dict[str, int] = {}
    other = set()
    for move, sources in raw.items():
        if move not in valid_moves:
            continue
        for src in sources:
            m = re.match(r"^(\d)L(\d+)$", src)
            if m and int(m.group(1)) == best_gen:
                lvl = int(m.group(2))  # 0 = learned on evolution
                levelup[move] = min(levelup.get(move, 999), lvl)
        if move not in levelup:
            other.add(move)
    return {
        "levelup": sorted(([lvl, mv] for mv, lvl in levelup.items()), key=lambda e: (e[0], e[1])),
        "other": sorted(other),
    }


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    with open(sys.argv[1], encoding="utf-8") as f:
        sd = json.load(f)
    csv_dir = sys.argv[2] if len(sys.argv) > 2 else None

    species_rows = {r["id"]: r for r in read_csv("pokemon_species", csv_dir)}
    genus = {}
    for r in read_csv("pokemon_species_names", csv_dir):
        if r["local_language_id"] == ENGLISH:
            genus[r["pokemon_species_id"]] = r["genus"]
    flavor: dict[str, tuple[int, str]] = {}
    for r in read_csv("pokemon_species_flavor_text", csv_dir):
        if r["language_id"] != ENGLISH:
            continue
        version = int(r["version_id"])
        current = flavor.get(r["species_id"])
        if current is None or version > current[0]:
            flavor[r["species_id"]] = (version, clean_text(r["flavor_text"]))
    pokemon_rows = read_csv("pokemon", csv_dir)
    by_identifier = {r["identifier"]: r for r in pokemon_rows}
    ev_yield: dict[str, dict] = defaultdict(dict)
    for r in read_csv("pokemon_stats", csv_dir):
        if r["effort"] and int(r["effort"]) > 0 and r["stat_id"] in STAT_IDS:
            ev_yield[r["pokemon_id"]][STAT_IDS[r["stat_id"]]] = int(r["effort"])

    def find_pokemon_row(name: str, num: int):
        ident = slug(name)
        if ident in by_identifier:
            return by_identifier[ident]
        candidates = [r for r in pokemon_rows if r["identifier"].startswith(ident + "-") and r["species_id"] == str(num)]
        if candidates:
            return sorted(candidates, key=lambda r: int(r["id"]))[0]
        defaults = [r for r in pokemon_rows if r["species_id"] == str(num) and r["is_default"] == "1"]
        return defaults[0] if defaults else None

    species_out = {}
    for sid, s in sd["species"].items():
        num = str(s["num"])
        row = species_rows.get(num, {})
        prow = find_pokemon_row(s["name"], s["num"])
        entry = dict(s)
        entry["catch_rate"] = int(row["capture_rate"]) if row.get("capture_rate") else 45
        entry["base_friendship"] = int(row["base_happiness"]) if row.get("base_happiness") else 50
        entry["growth_rate"] = GROWTH_RATES.get(row.get("growth_rate_id", ""), "medium-fast")
        entry["legendary"] = row.get("is_legendary") == "1"
        entry["mythical"] = row.get("is_mythical") == "1"
        entry["baby"] = row.get("is_baby") == "1"
        entry["hatch_cycles"] = int(row["hatch_counter"]) if row.get("hatch_counter") else 20
        entry["genus"] = genus.get(num, "")
        entry["flavor"] = flavor.get(num, (0, ""))[1]
        if prow:
            entry["sprite_id"] = int(prow["id"])
            entry["base_experience"] = int(prow["base_experience"]) if prow["base_experience"] else 64
            entry["ev_yield"] = ev_yield.get(prow["id"], {})
            if prow.get("height"):
                entry.setdefault("heightm", int(prow["height"]) / 10)
            if prow.get("weight"):
                entry.setdefault("weightkg", int(prow["weight"]) / 10)
        else:
            entry["sprite_id"] = s["num"]
            entry["base_experience"] = 64
            entry["ev_yield"] = {}
        species_out[sid] = entry

    # Drop references to formes we filtered out (CAP, LGPE, Gmax, ...).
    for entry in species_out.values():
        if entry.get("otherFormes"):
            entry["otherFormes"] = [f for f in entry["otherFormes"] if re.sub(r"[^a-z0-9]", "", f.lower()) in species_out]
        if entry.get("evos"):
            entry["evos"] = [f for f in entry["evos"] if re.sub(r"[^a-z0-9]", "", f.lower()) in species_out]

    valid_moves = set(sd["moves"].keys())
    learnsets_out = {}
    raw_ls = sd["learnsets"]
    for sid, s in sd["species"].items():
        raw = dict(raw_ls.get(sid, {}))
        base_id = re.sub(r"[^a-z0-9]", "", (s.get("changesFrom") or s.get("baseSpecies") or "").lower())
        own_levelup = any(re.match(r"^\dL", src) for srcs in raw.values() for src in srcs)
        if base_id and base_id != sid and not own_levelup:
            merged = dict(raw_ls.get(base_id, {}))
            for move, srcs in raw.items():
                merged[move] = list(srcs) + merged.get(move, [])
            raw = merged
        if raw:
            learnsets_out[sid] = level_up_learnset(raw, valid_moves)

    typechart = {}
    for defender, taken in sd["types"].items():
        for attacker, code in taken.items():
            if attacker not in sd["types"]:
                continue
            mult = {0: 1, 1: 2, 2: 0.5, 3: 0}[code]
            typechart.setdefault(attacker, {})[defender] = mult

    def dump(name, obj):
        path = os.path.join(DATA, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        print(f"wrote {path} ({os.path.getsize(path) // 1024} KiB, {len(obj)} entries)")

    dump("species.json", species_out)
    dump("moves.json", sd["moves"])
    dump("abilities.json", sd["abilities"])
    dump("natures.json", sd["natures"])
    dump("typechart.json", typechart)
    dump("learnsets.json", learnsets_out)


if __name__ == "__main__":
    main()
