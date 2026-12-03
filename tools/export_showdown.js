// Export Pokémon Showdown data (via the @pkmn/dex npm package) to plain JSON.
//
// Usage:
//   npm install @pkmn/dex
//   node tools/export_showdown.js > /tmp/showdown.json
//   python3 tools/build_data.py /tmp/showdown.json
//
// The bot itself never runs this; it reads the generated files in data/.
const {Dex} = require('@pkmn/dex');

const BAD_SPECIES = new Set(['CAP', 'Custom', 'LGPE', 'Future']);
const BAD_MOVES = new Set(['CAP', 'LGPE', 'Gmax', 'Future']);

function pick(obj, keys) {
  const out = {};
  for (const k of keys) if (obj[k] !== undefined && obj[k] !== '' && obj[k] !== null) out[k] = obj[k];
  return out;
}

(async () => {
  const species = {};
  for (const s of Dex.species.all()) {
    if (s.num < 1 || s.num > 1025) continue;
    if (BAD_SPECIES.has(s.isNonstandard)) continue;
    if (s.forme && /Gmax|Totem/.test(s.forme)) continue;
    const entry = pick(s, [
      'num', 'name', 'baseSpecies', 'forme', 'types', 'baseStats', 'abilities', 'heightm', 'weightkg',
      'genderRatio', 'gender', 'eggGroups', 'prevo', 'evos', 'evoType', 'evoLevel', 'evoItem',
      'evoCondition', 'evoMove', 'otherFormes', 'changesFrom', 'gen', 'tier', 'natDexTier', 'color',
      'isNonstandard', 'battleOnly', 'requiredItem', 'cosmeticFormes',
    ]);
    entry.id = s.id;
    species[s.id] = entry;
  }

  const moves = {};
  for (const m of Dex.moves.all()) {
    if (BAD_MOVES.has(m.isNonstandard) || m.isZ || m.isMax) continue;
    if (m.num <= 0) continue;
    const entry = pick(m, [
      'num', 'name', 'type', 'category', 'basePower', 'accuracy', 'pp', 'priority', 'target',
      'boosts', 'status', 'volatileStatus', 'secondaries', 'self', 'drain', 'recoil', 'heal',
      'multihit', 'critRatio', 'willCrit', 'ohko', 'damage', 'selfdestruct', 'stallingMove',
      'mindBlownRecoil', 'struggleRecoil', 'shortDesc', 'desc', 'gen', 'isNonstandard', 'forceSwitch',
      'selfSwitch', 'sideCondition', 'weather', 'pseudoWeather', 'thawsTarget', 'breaksProtect',
    ]);
    entry.flags = Object.keys(m.flags || {});
    moves[m.id] = entry;
  }

  const abilities = {};
  for (const a of Dex.abilities.all()) {
    if (a.num <= 0 || BAD_SPECIES.has(a.isNonstandard)) continue;
    abilities[a.id] = pick(a, ['num', 'name', 'shortDesc', 'desc', 'gen']);
  }

  const natures = {};
  for (const n of Dex.natures.all()) natures[n.id] = pick(n, ['name', 'plus', 'minus']);

  const types = {};
  for (const t of Dex.types.all()) {
    if (t.isNonstandard) continue;
    types[t.name] = t.damageTaken;
  }

  const learnsets = {};
  for (const id of Object.keys(species)) {
    const ls = await Dex.learnsets.get(id);
    if (ls && ls.learnset) learnsets[id] = ls.learnset;
  }

  process.stdout.write(JSON.stringify({species, moves, abilities, natures, types, learnsets}));
})();
