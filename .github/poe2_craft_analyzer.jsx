const { useState, useEffect, useRef, useMemo } = React;

const MODEL_NAME = "gemini-3-flash-preview";
const apiKey = ""; // Injected automatically by wraeclast_desktop_app.py

const POE_NINJA_LEAGUES = [
  "Conquerors of Wraeclast",
  "HC Conquerors of Wraeclast",
  "SSF Conquerors of Wraeclast",
  "HC SSF Conquerors of Wraeclast",
  "Standard",
  "Hardcore",
];

const DEFAULT_MARKET = {
  league: "Conquerors of Wraeclast",
  divineToExalt: 185,
  exaltedOrb: 1,
  chaosOrb: 4.5,
  greaterChaosOrb: 18,
  perfectChaosOrb: 75,
  annulmentOrb: 42,
  vaalOrb: 6,
  fracturingOrb: 320,
  omenSinistral: 65,
  omenDextral: 65,
  omenWhittling: 140,
  omenErasure: 95,
  ancientJawbone: 55,
  bloodvialKomaki: 120,
  lastSynced: "Dec 2026 baseline",
  sources: [],
};

const EMPTY_ITEM = {
  name: "",
  base: "",
  rarity: "Rare",
  ilvl: 82,
  quality: 0,
  sockets: 0,
  implicits: [],
  prefixes: [],
  suffixes: [],
};

const ITEM_PRESETS = [
  {
    name: "Dusk Scratch",
    base: "Galvanic Wand",
    rarity: "Rare",
    ilvl: 78,
    quality: 0,
    sockets: 0,
    implicits: ["Level 18 Galvanic Field"],
    prefixes: [
      { tier: "T2", group: "spell_damage", text: "44% more Spell Damage" },
      { tier: "T3", group: "max_mana", text: "+94 to maximum Mana" },
      { tier: "T1", group: "spell_skills", text: "+2 to Level of all Spell Skills" },
    ],
    suffixes: [
      { tier: "T3", group: "cast_speed", text: "17% increased Cast Speed" },
    ],
  },
  {
    name: "Blood Core",
    base: "Engraved Crossbow",
    rarity: "Rare",
    ilvl: 84,
    quality: 20,
    sockets: 2,
    implicits: ["Loads an additional Bolt"],
    prefixes: [
      { tier: "T3", group: "flat_lightning", text: "Adds 12 to 188 Lightning Damage" },
      { tier: "T3", group: "flat_cold", text: "Adds 24 to 42 Cold Damage" },
    ],
    suffixes: [
      { tier: "T1", group: "proj_skills", text: "+4 to Level of all Projectile Skills" },
      { tier: "T1", group: "life_leech", text: "Leech 6% of Physical Attack Damage as Life" },
    ],
  },
  {
    name: "Bramble Bolt",
    base: "Visceral Quiver",
    rarity: "Rare",
    ilvl: 82,
    quality: 0,
    sockets: 0,
    implicits: ["24% increased Critical Hit Chance"],
    prefixes: [
      { tier: "T2", group: "flat_phys", text: "Adds 14 to 24 Physical Damage to Attacks" },
    ],
    suffixes: [
      { tier: "T1", group: "proj_skills", text: "+1 to Level of all Projectile Skills" },
      { tier: "T2", group: "attack_speed", text: "11% increased Attack Speed" },
      { tier: "T3", group: "proj_speed", text: "22% increased Projectile Speed" },
    ],
  },
];

// Simplified PoE2 mod-weight pools for Phase 2 EV simulation
const MOD_POOLS = {
  wand: {
    prefix: [
      { group: "spell_damage", label: "% Spell Damage (T1–T2)", weight: 1000, hitWeight: 250, minIlvl: 72 },
      { group: "flat_lightning", label: "Flat Lightning to Spells", weight: 1200, hitWeight: 300, minIlvl: 65 },
      { group: "max_mana", label: "Maximum Mana", weight: 1400, hitWeight: 350, minIlvl: 60 },
      { group: "spell_skills", label: "+Spell Skill Levels", weight: 300, hitWeight: 100, minIlvl: 75 },
    ],
    suffix: [
      { group: "cast_speed", label: "Cast Speed (T1–T2)", weight: 1000, hitWeight: 300, minIlvl: 68 },
      { group: "crit_chance", label: "Spell Crit Chance (T1–T2)", weight: 900, hitWeight: 250, minIlvl: 70 },
      { group: "crit_bonus", label: "Critical Damage Bonus", weight: 800, hitWeight: 250, minIlvl: 72 },
      { group: "mana_regen", label: "Mana Regeneration", weight: 1200, hitWeight: 200, minIlvl: 40 },
    ],
  },
  crossbow: {
    prefix: [
      { group: "flat_phys", label: "Flat Physical Damage", weight: 1100, hitWeight: 250, minIlvl: 65 },
      { group: "pct_phys", label: "% Physical Damage", weight: 900, hitWeight: 200, minIlvl: 70 },
      { group: "flat_lightning", label: "Flat Lightning Damage", weight: 1100, hitWeight: 300, minIlvl: 65 },
      { group: "flat_cold", label: "Flat Cold Damage", weight: 1100, hitWeight: 300, minIlvl: 65 },
    ],
    suffix: [
      { group: "attack_speed", label: "Attack Speed (T1–T2)", weight: 950, hitWeight: 30