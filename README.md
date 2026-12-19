# ffpr-nes-gameplay
Mod to restore NES/PSX Normal Mode gameplay to the Final Fantasy Pixel Remaster

A Magicite data mod for FINAL FANTASY (Pixel Remaster, Steam). It is generated from your own
Magicite export by `tools/build.py`, so after a game patch you re-export and rebuild instead of
re-editing CSVs by hand.

## Variants (profiles)

| Profile | What it is |
|---|---|
| `profiles/nes.json` | NES values with the bugs fixed: NES monster types, elements, stats and boss HP; NES EXP curve, level cap 50, growth, starting stats and gil; NES prices and shop stock; NES encounter weights |
| `profiles/ps1-normal.json` | Same, but with Origins Normal Mode boss HP (Warmech, fiends and Chaos doubled; Vampire stays 156) |
| `profiles/ps1-easy.json` | PS1 Normal plus Origins Easy Mode leveling: Easy EXP curve, Easy spell charges (cap 99, Knight and Ninja included) and level cap 99. Vampire 280 HP. Easy Mode prices are not changed yet |

Every option in a profile is one of the numbered choices in the design pick-list. Choices that kept
the PR behavior are listed in the profile too, so a profile reads as a complete record.

## Build

1. In `BepInEx/config/silvris.magicite.cfg` set Export Enabled to true and start the game once.
2. Run:

   ```
   python3 tools/build.py --export "<MagiciteExport>/master" --maps "<MagiciteExport>" --profile profiles/nes.json --out dist
   ```

   `--maps` points at the export folder holding the `map_XXXXX` groups; it is only needed when the
   profile restores NES treasure chests.

3. `dist/` is laid out like the game folder: copy (or zip) its `FINAL FANTASY_Data` folder into
   `steamapps/common/FINAL FANTASY PR`. The mod lands in `StreamingAssets/Magicite/<mod name>/master/`,
   with `keys/Export.json` listing the tables it changes.

Only rows that change are written, as Magicite partial CSVs with the full header row.

## Data sources

- `data/nes/` holds values extracted from the NES ROM data tables in the
  [FF1 disassembly](https://github.com/Entroper/FF1Disassembly): enemies, weapons, armor, spells,
  item prices, the EXP table and per-class level-up data.
- `data/oldmod/` holds rows from the "NES (Easy)" mode of
  [Origins Normal Mode Rebalancing](https://www.nexusmods.com/finalfantasypixelremaster/mods/20)
  v.27 by randyrobbinsmusic (with work from hpgross, Jikkie and others) that differ from the current
  PR data, plus its NES shop stock per shop group (`shop_stock.json`): encounter weights, Peninsula of Power and South River encounter areas,
  starting stats and equipment, and hit%/magic defense growth. Ask the author before releasing
  anything built from these rows publicly.
- `data/oldmod/chests.json` holds the old mod's 42 NES chest restores (keyed by map and flag id);
  `data/oldmod/monster_ai/` and `ai_*.csv` hold MussMuss's NES and PSX AI scripts and their helper rows.
- Monster AI scripts, if used, come from MussMuss's FF1 AI rewrite (via the old mod). Joseph will ask MussMuss before a public release.
- `data/ps1easy/leveling.json` holds the Origins Easy Mode EXP and spell-charge tables from Red
  Scarlet's "Experience/Magic Levels Easy Mode-FF1" FAQ (GameFAQs, 2003). One FAQ typo is fixed:
  Red Mage Lv66 level-5 charges are 36, not 26. The FAQ asks for credit and permission before reuse,
  so ask before a public release. The mage-class charges match Joseph's "Easy Mode Spell Levels" mod.

## Data mapping

- NES enemy family bits to PR `species`: 01 Magical→8, 02 Dragon→7, 04 Giant→6, 08 Undead→5,
  10 Were→4, 20 Aquatic→3, 40 Mage→2, 80 Regenerative→1.
- NES element bits to PR attributes: 01 Status→5, 02 Poison/Stone→6, 04 Time→7, 08 Death→8,
  10 Fire→1, 20 Ice→2, 40 Bolt→3, 80 Earth→4. PR attribute 9 is Holy. In `attribute_group`,
  type 1 is a weakness and type 2 a resistance.
- New species and attribute groups are added after the game's highest group id when no existing group
  has the exact set needed.

## Not done yet

- Encounter rates follow the NES per-step chances: overworld 10/256, dungeons 8/256, Sky Castle 5F 24/256, the Temple of Fiends
  revisited Earth/Fire/Water/Air floors 9-12/256 and the Chaos floor 1/256. The ship's 3/256 is done by giving sea tiles
  (foot_information id 10) a smaller step value. Whether the game reads that per-terrain value is still to be confirmed in game;
  if sea battles stay as frequent as on land, it needs a plugin.
- Morale-based fleeing and FEAR: `plugin/NesEnemyMorale` (BepInEx). Tested in game: morale checks and FEAR work.
- Monk/Master unarmed formulas: PR's hardcoded formula uses Vitality, so with NES starting stats
  (VIT 20) an early Monk's fists beat Nunchaku. `plugin/NesMonkUnarmed` (BepInEx) restores
  Attack = Level x 2 unarmed and Defense = Level unarmored. Tested in game: working.
