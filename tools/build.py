#!/usr/bin/env python3
"""Generate the FF1 Pixel Remaster NES-gameplay Magicite mod.

Usage:
    python3 tools/build.py --export <MagiciteExport>/master --profile profiles/nes.json --out dist

<MagiciteExport>/master is the folder Magicite writes when "Export Enabled" is on
(it holds keys/Export.json and Assets/GameAssets/Serial/Data/Master/*.csv).
The output is a Magicite mod folder: copy dist/<mod name> into StreamingAssets/Magicite/.

Only rows that change are written (Magicite partial CSVs), each with the full header,
so the mod layers cleanly over the game's own data and other partial mods.
"""
import argparse
import collections
import csv
import glob
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MASTER_REL = 'Assets/GameAssets/Serial/Data/Master'

# NES bit -> PR id tables (derived in the analysis: see README "Data mapping")
NES_FAMILY_TO_SPECIES = {0x01: 8, 0x02: 7, 0x04: 6, 0x08: 5, 0x10: 4, 0x20: 3, 0x40: 2, 0x80: 1}
#   PR species: 1 Regen, 2 Mage, 3 Aquatic, 4 Were, 5 Undead, 6 Giant, 7 Dragon, 8 Magical
NES_ELEMENT_TO_ATTR = {0x01: 5, 0x02: 6, 0x04: 7, 0x08: 8, 0x10: 1, 0x20: 2, 0x40: 3, 0x80: 4}
#   PR attributes: 1 Fire, 2 Ice, 3 Bolt, 4 Earth, 5 Status, 6 Poison/Stone, 7 Time, 8 Death, 9 Holy
ATTR_HOLY = 9
ATTR_TYPE_WEAK = 1
ATTR_TYPE_RESIST = 2

# NES weapon index (0-39) -> PR weapon id, NES armor index -> PR armor id (matched by name/stats)
WEAPON_MAP = [43, 2, 57, 10, 53, 12, 45, 35, 44, 3, 61, 11, 17, 46, 36, 4, 20, 54, 48, 22,
              25, 15, 18, 28, 16, 13, 14, 59, 49, 58, 60, 26, 62, 21, 6, 55, 19, 39, 31, 42]
ARMOR_MAP = [5, 16, 17, 19, 22, 18, 21, 20, 24, 25, 27, 28, 29, 31, 7, 8, 32, 34, 35, 37,
             36, 39, 41, 33, 44, 46, 55, 56, 58, 59, 57, 54, 62, 63, 64, 68, 65, 66, 69, 73]
# NES spell index (0-63) -> PR ability id
SPELL_MAP = [5, 7, 6, 8, 9, 11, 10, 12, 15, 14, 16, 13, 17, 19, 18, 20,
             21, 23, 22, 24, 25, 27, 26, 28, 29, 31, 30, 32, 33, 35, 34, 36,
             37, 39, 38, 40, 41, 43, 42, 44, 45, 47, 46, 48, 49, 51, 50, 52,
             53, 55, 54, 56, 57, 59, 58, 60, 61, 63, 62, 64, 65, 67, 66, 68]
# NES consumables -> PR item id
ITEM_MAP = {0x16: 16, 0x17: 17, 0x18: 18, 0x19: 1, 0x1A: 10, 0x1B: 13}
#   Tent->Sleeping Bag, Cabin->Tent, House->Cottage, Heal->Potion, Pure->Antidote, Soft->Gold Needle

CLASSES = ['Fighter', 'Thief', 'BlackBelt', 'RedMage', 'WhiteMage', 'BlackMage']
BOSS_IDS = {16, 106, 114, 61, 129, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128}


def bits(value, table):
    return {table[b] for b in table if value & b}


class Table:
    """One master CSV: vanilla rows plus the edits the profile makes."""

    def __init__(self, path):
        with open(path, encoding='utf-8-sig', newline='') as fh:
            text = fh.read()
        self.newline = '\r\n' if '\r\n' in text else '\n'
        reader = csv.DictReader(io.StringIO(text))
        self.header = reader.fieldnames
        self.rows = collections.OrderedDict((r['id'], r) for r in reader)
        self.vanilla = {k: dict(v) for k, v in self.rows.items()}

    def set(self, rid, **values):
        rid = str(rid)
        row = self.rows[rid]
        for k, v in values.items():
            if k not in row:
                raise KeyError(f'{k} not a column')
            row[k] = str(v)

    def add(self, values):
        row = {h: '0' for h in self.header}
        row.update({k: str(v) for k, v in values.items()})
        self.rows[row['id']] = row

    def next_id(self):
        return max(int(k) for k in self.rows) + 1

    def changed(self):
        return [r for k, r in self.rows.items() if self.vanilla.get(k) != r]

    def write_partial(self, path):
        rows = self.changed()
        if not rows:
            return 0
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=self.header, lineterminator=self.newline)
            w.writeheader()
            w.writerows(rows)
        return len(rows)


class Groups:
    """species_group / attribute_group: a group id names a set of members."""

    def __init__(self, table, member_cols):
        self.t = table
        self.cols = member_cols
        self.by_set = {}
        members = collections.defaultdict(set)
        for r in table.rows.values():
            members[r['group_id']].add(tuple(int(r[c]) for c in member_cols))
        for g, s in members.items():
            self.by_set.setdefault(frozenset(s), g)
        self.members = members

    def get(self, member_set):
        """Group id for this exact set of members, creating a group if none exists. Empty set -> 0."""
        member_set = frozenset(member_set)
        if not member_set:
            return '0'
        if member_set in self.by_set:
            return self.by_set[member_set]
        gid = str(max(int(g) for g in self.members) + 1)
        for m in sorted(member_set):
            row = {'id': self.t.next_id(), 'group_id': gid}
            row.update(dict(zip(self.cols, m)))
            if 'mes_id_name' in self.t.header:
                row['mes_id_name'] = 'None'
            self.t.add(row)
        self.members[gid] = set(member_set)
        self.by_set[member_set] = gid
        return gid


def load_json(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
        return json.load(fh)


def load_partial(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8', newline='') as fh:
        return list(csv.DictReader(fh))


def apply_rows(table, rows):
    for r in rows:
        if r['id'] in table.rows:
            table.set(r['id'], **{k: v for k, v in r.items() if k != 'id'})
        else:
            table.add(r)


# ---------------------------------------------------------------- monsters

def build_monsters(T, p, nes):
    mon, sg, ag = T['monster'], Groups(T['species_group'], ['species_id']), \
        Groups(T['attribute_group'], ['attribute_id', 'type_id'])
    for rid, r in mon.rows.items():
        i = int(rid) - 1
        if i >= 128:
            continue
        n = nes[i]
        if p['monster_types'] == 'nes':
            r['species'] = sg.get({(s,) for s in bits(n['family'], NES_FAMILY_TO_SPECIES)})
        if p['monster_elements'] == 'nes':
            old = ag.members.get(r['resistance_attribute'], set())
            weak = bits(n['weak'], NES_ELEMENT_TO_ATTR)
            if p['undead_holy_weakness'] == 'pr' and (ATTR_HOLY, ATTR_TYPE_WEAK) in old:
                weak.add(ATTR_HOLY)
            resist = bits(n['resist'], NES_ELEMENT_TO_ATTR)
            members = {(a, ATTR_TYPE_WEAK) for a in weak} | {(a, ATTR_TYPE_RESIST) for a in resist}
            r['resistance_attribute'] = ag.get(members)
        if p['monster_stats'] == 'nes':
            for col, key in (('hp', 'hp'), ('exp', 'exp'), ('gill', 'gp'), ('attack', 'str'),
                             ('defense', 'defense'), ('accuracy_rate', 'hitrate'),
                             ('attack_count', 'hits'), ('evasion_rate', 'evade'),
                             ('magic_evasion_rate', 'mdef'), ('critical_rate', 'crit')):
                r[col] = str(n[key])
        if p['item_drops'] == 'none':
            r['drop_rate'] = '0'
    # id 129 is PR's second Vampire row (not in the NES table): keep it in step with id 61
    if p['monster_stats'] == 'nes' and '129' in mon.rows:
        for col in ('hp', 'attack', 'defense'):
            mon.rows['129'][col] = mon.rows['61'][col]
    for rid, hp in p.get('boss_hp_override', {}).items():
        mon.set(rid, hp=hp)


# ---------------------------------------------------------------- equipment

def build_equipment(T, p, items):
    wep, arm = T['weapon'], T['armor']
    sg = Groups(T['species_group'], ['species_id'])
    for i, pid in enumerate(WEAPON_MAP):
        n = items['weapons'][i]
        r = wep.rows[str(pid)]
        if p['weapon_crit'] == 'intended':
            r['critical_rate'] = str(n['crit'])
        if p['equipment_prices'] == 'nes':
            r['buy'] = str(n['price'])
            r['sell'] = str(n['price'] // 2)
    if p['flame_sword_slays'] == 'nes':
        n = items['weapons'][19]
        wep.set(WEAPON_MAP[19], effective_species=sg.get({(s,) for s in bits(n['cat'], NES_FAMILY_TO_SPECIES)}))
    for i, pid in enumerate(ARMOR_MAP):
        n = items['armor'][i]
        r = arm.rows[str(pid)]
        is_robe = i in (14, 15)   # White/Black Shirt: never sold, so this only sets the sell price
        if (is_robe and p['robe_prices'] == 'nes') or (not is_robe and p['equipment_prices'] == 'nes'):
            r['buy'] = str(n['price'])
            r['sell'] = str(max(1, n['price'] // 2))


# ---------------------------------------------------------------- spells

def build_spells(T, p, items):
    ab = T['ability']
    for i, pid in enumerate(SPELL_MAP):
        it = items['items'][0xB0 + i]
        r = ab.rows[str(pid)]
        if p['spell_prices'] == 'nes':
            r['buy'] = str(it['price'])
            r['sell'] = str(it['price'] // 2)
    if p['hel2_power'] == 'nes':
        ab.set(SPELL_MAP[35], standard_value=48)
    if p['dia_holy'] == 'nes':
        for i in (1, 17, 34, 49):
            ab.set(SPELL_MAP[i], attribute_id=0)
    if p['status_elements'] == 'nes':
        ab.set(SPELL_MAP[9], attribute_id=5)    # MUTE: Status
        ab.set(SPELL_MAP[28], attribute_id=0)   # SLP2: none
    if p.get('sabr_hit') == 'nes':
        # SABR's condition (20) uses parameter group 1: +16 attack (param 10), +10 hit% (param 16).
        pg = T['parameter_group']
        for rid, r in pg.rows.items():
            if r['group_id'] == '1' and r['parameter_id'] == '16':
                pg.set(rid, value=0)
    if p.get('enemy_flee') == 'always':
        # Ability 95 is the enemy flee action. Vanilla accuracy 10 lets it "miss"; NES runs never fail.
        ab.set(95, accuracy_rate=100)
    if p.get('arub_elements') == 'nes':
        # ARUB (condition 26): NES resists Earth, Death and Status only (not Poison/Stone, Time).
        groups = Groups(T['attribute_group'], ['attribute_id', 'type_id'])
        gid = groups.get({(4, ATTR_TYPE_RESIST), (8, ATTR_TYPE_RESIST), (5, ATTR_TYPE_RESIST)})
        T['condition'].set(26, attribute_group_id=gid)


# ---------------------------------------------------------------- leveling

def build_leveling(T, p, lev):
    if p['exp_table'] == 'nes':
        ex = T['exp_table']
        cap = int(p['level_cap'])
        for r in ex.rows.values():
            lv = int(r['lv'])
            if 2 <= lv <= 50:
                r['total_exp'] = str(lev['exp_to_reach_level'][str(lv)])
            elif lv > 50:
                # levels past 50 have no NES data; keep PR's spacing on top of the NES level-50 total
                base50 = int(ex.vanilla[next(k for k, v in ex.vanilla.items() if v['lv'] == '50')]['total_exp'])
                r['total_exp'] = str(lev['exp_to_reach_level']['50'] + int(ex.vanilla[r['id']]['total_exp']) - base50)
    gc = T['game_constant_int']
    for rid, row in gc.rows.items():
        if row['key_name'] == 'MAX_LV':
            gc.set(rid, value1=p['level_cap'])
    if p['stat_growth'] == 'nes':
        # Old mod growth rows carry NES hit%/magic-defense growth and spell charges.
        apply_rows(T['growth_curve'], load_partial('data/oldmod/growth_curve.csv'))
        g = T['growth_curve']
        for r in g.rows.values():
            grp = int(r['group_id'])
            if not 1 <= grp <= 12:
                continue
            lv = int(r['lv'])
            if not 2 <= lv <= 50:
                continue
            b0 = lev['levelup'][CLASSES[(grp - 1) % 6]][lv - 2]['byte0']
            r['hp_value1'] = str((b0 >> 5) & 1)
            r['strength'] = str((b0 >> 4) & 1)
            r['agility'] = str((b0 >> 3) & 1)
            r['intelligence'] = str((b0 >> 2) & 1)
            r['vitality'] = str((b0 >> 1) & 1)
            r['luck'] = str(b0 & 1)
    if p.get('exp_table') == 'ps1_easy' or p.get('spell_charges') == 'ps1_easy':
        build_easy_leveling(T, p, load_json('data/ps1easy/leveling.json'))
    if p['starting_stats'] == 'nes' or p['starting_equipment'] == 'none':
        cs = T['character_status']
        for r in load_partial('data/oldmod/character_status.csv'):
            row = cs.rows[r['id']]
            for k, v in r.items():
                is_equip = k.startswith('content_id')
                if (is_equip and p['starting_equipment'] == 'none') or \
                        (not is_equip and p['starting_stats'] == 'nes'):
                    row[k] = v
    if p['starting_gil'] == 'nes':
        ini = T['initialize_data']
        ini.set(5, value1=400)


# growth_curve groups 1-12 = Warrior, Thief, Monk, Red/White/Black Mage, then the promoted classes.
EASY_CHARGE_GROUPS = {4: 'red', 5: 'white', 6: 'black', 10: 'red', 11: 'white', 12: 'black',
                      7: 'knight', 8: 'ninja'}


def build_easy_leveling(T, p, easy):
    """Origins Easy Mode EXP curve and spell charges (Red Scarlet's tables)."""
    if p.get('exp_table') == 'ps1_easy':
        ex = T['exp_table']
        for rid, r in ex.rows.items():
            lv = r['lv']
            if lv in easy['exp_to_reach_level'] and lv != '1':
                ex.set(rid, total_exp=easy['exp_to_reach_level'][lv])
    if p.get('spell_charges') == 'ps1_easy':
        # Charges are written as the FAQ's totals at each level, the same way Joseph's
        # "Easy Mode Spell Levels" Magicite mod writes them for the mage classes.
        # Knight/Ninja use the same format. Per-level gains there would give fewer charges
        # than totals under any reading, and Joseph saw too few with totals; the likely cause
        # is that charges only refresh at the next level-up after class change.
        g = T['growth_curve']
        for rid, r in g.rows.items():
            name = EASY_CHARGE_GROUPS.get(int(r['group_id']))
            lv = int(r['lv'])
            if name is None or not 2 <= lv <= 99:
                continue
            g.set(rid, **{f'magical_times{i + 1}': v for i, v in enumerate(easy['charges'][name][str(lv)])})
        gc = T['game_constant_int']
        for rid, row in gc.rows.items():
            if row['key_name'] == 'MAX_MAGICAL_TIMES':
                gc.set(rid, value1=99)


# ---------------------------------------------------------------- items, shops, encounters

def build_items(T, p, items):
    it = T['item']
    if p['potion_healing'] == 'nes':
        it.set(1, standard_value=30)
        it.set(2, standard_value=100)       # Hi-Potion: Origins value
    if p['item_prices'] == 'nes':
        for nes_id, pid in ITEM_MAP.items():
            price = items['items'][nes_id]['price']
            it.set(pid, buy=price, sell=price // 2)
        for pid, price in p.get('pr_only_item_prices', {}).items():
            it.set(pid, buy=price, sell=price // 2)
    if p['bottled_faerie_price'] == 'nes':
        it.set(58, buy=50000)
    if p['shop_stock'] == 'nes':
        build_shop_stock(T['product'], load_json('data/oldmod/shop_stock.json')['groups'])


UNUSED_SHOP_GROUP = '999'


def build_shop_stock(prod, wanted):
    """Give each shop group exactly the wanted items, in order.

    Row ids differ between game versions, so shops are matched by group id and items by content id
    (both stable). A group's existing rows are reused in id order; rows left over move to an unused
    group so no shop shows them; extra rows are added if a shop needs more than it had.
    """
    by_group = collections.defaultdict(list)
    for rid in sorted(prod.rows, key=int):
        by_group[prod.rows[rid]['group_id']].append(rid)
    for gid, contents in wanted.items():
        rows = by_group.get(gid, [])
        for i, content in enumerate(contents):
            if i < len(rows):
                prod.set(rows[i], content_id=content)
            else:
                prod.add({'id': prod.next_id(), 'content_id': content, 'group_id': gid,
                          'coefficient': 0, 'purchase_limit': 0})
        for rid in rows[len(contents):]:
            prod.set(rid, group_id=UNUSED_SHOP_GROUP)


def build_encounters(T, p):
    if p['formation_weights'] == 'nes':
        apply_rows(T['monster_set'], load_partial('data/oldmod/monster_set.csv'))
        # The old mod's monster_set rows point at NES formations PR lacks (parties 831+) and at
        # parties whose enemy counts it changed to NES-possible ones; port those parties too.
        apply_rows(T['monster_party'], load_partial('data/oldmod/monster_party.csv'))
    if p['peninsula_south_river'] == 'restore':
        apply_rows(T['encount_area'], load_partial('data/oldmod/encount_area.csv'))
    if p.get('encounter_rate') == 'nes':
        build_nes_encounter_rate(T, p)


# NES battle chance per step, out of 256 (Entroper disassembly: bank 0F @Fighting for the
# overworld and ship, lut_BattleRates for the rest). PR map ids for the maps that differ from 8/256.
NES_RATE_OVERWORLD = 10
NES_RATE_SHIP = 3
NES_RATE_DUNGEON = 8
NES_RATE_BY_MAP = {
    112: 24,  # Sky Castle 5F (WarMech floor), Map_30111_5
    116: 9,   # Temple of Fiends revisited, Earth floor, Map_30121_4
    117: 10,  # Fire floor, Map_30121_5
    118: 11,  # Water floor, Map_30121_6
    119: 12,  # Air floor, Map_30121_7
    120: 1,   # Chaos floor, Map_30121_8
}
SEA_FOOT_ID = 10   # foot_information id of sea tiles (encount_area foot10 = the sea monster set)
STEP_UNIT = 10     # counter units taken off per step, used for every map and every land terrain


def nes_step_range(rate):
    """PR picks a uniform counter in [min, max]; match the NES average of 256/rate steps."""
    avg = 256 / rate
    lo = max(1, round(0.42 * avg))
    return lo, round(2 * avg - lo)


def build_nes_encounter_rate(T, p):
    # PR counts a random required_steps_min..max counter down by subtract_steps per step. Which of
    # map.subtract_steps and foot_information.subtract_steps (per terrain) the game uses is not
    # visible from the interop assemblies, so both get the same unit and only the sea differs.
    mp = T['map']
    for rid, r in mp.rows.items():
        if not int(r['subtract_steps']) or (r['encount_area_grid_id'] == '0' and r['monster_set_id'] == '0'):
            continue
        if int(rid) in NES_RATE_BY_MAP:
            rate = NES_RATE_BY_MAP[int(rid)]
        elif r['encount_area_grid_id'] != '0':
            rate = NES_RATE_OVERWORLD
        else:
            rate = NES_RATE_DUNGEON
        lo, hi = nes_step_range(rate)
        mp.set(rid, required_steps_min=lo * STEP_UNIT, required_steps_max=hi * STEP_UNIT,
               subtract_steps=STEP_UNIT)
    foot = T['foot_information']
    ow_lo, ow_hi = nes_step_range(NES_RATE_OVERWORLD)
    sea_step = STEP_UNIT
    if p.get('sea_encounter_rate') == 'nes':
        # Ship battles at 3/256 instead of 10/256: take fewer units off per sea step.
        sea_step = round(STEP_UNIT * NES_RATE_SHIP / NES_RATE_OVERWORLD)
    for rid in foot.rows:
        foot.set(rid, subtract_steps=sea_step if int(rid) == SEA_FOOT_ID else STEP_UNIT)


# ---------------------------------------------------------------- main

TABLES = ['monster', 'species_group', 'attribute_group', 'weapon', 'armor', 'ability', 'exp_table',
          'game_constant_int', 'growth_curve', 'character_status', 'initialize_data', 'item',
          'product', 'monster_set', 'monster_party', 'encount_area', 'map', 'foot_information', 'parameter_group', 'condition',
          'condition_group', 'function', 'function_group']
RES_MAP_REL = 'Assets/GameAssets/Serial/Res/Map'
RES_AI_REL = 'Assets/GameAssets/Serial/Res/Battle/MonsterAI'


# ---------------------------------------------------------------- chests and monster AI (Res assets)

def entity_objects(node):
    for layer in node.get('layers', []):
        yield from layer.get('objects', []) or []
        yield from entity_objects(layer)


def build_chests(p, maps_export):
    """NES chest contents (old mod's restores) applied to the current game's map files.
    Returns {group: {key: json}} for the Magicite map groups that change."""
    out = {}
    if p.get('treasure_chests') != 'nes':
        return out
    if not maps_export:
        sys.exit('treasure_chests=nes needs --maps (Magicite export of the map groups)')
    wanted = load_json('data/oldmod/chests.json')
    done = set()
    for path in glob.glob(os.path.join(maps_export, '**', 'entity_default.json'), recursive=True):
        sub = os.path.basename(os.path.dirname(path))           # Map_30101_1
        mapdir = os.path.basename(os.path.dirname(os.path.dirname(path)))   # Map_30101
        with open(path, encoding='utf-8-sig') as fh:
            data = json.load(fh)
        hit = False
        for o in entity_objects(data):
            props = {x['name']: x for x in o.get('properties', [])}
            if props.get('object_type', {}).get('value') != 7 or 'content_id' not in props:
                continue
            k = f"{sub.lower()}|{props['flag_id']['value']}"
            if k in wanted:
                props['content_id']['value'] = wanted[k]['content_id']
                props['content_num']['value'] = wanted[k]['content_num']
                done.add(k)
                hit = True
        if hit:
            out.setdefault(mapdir.lower(), {})[f'{sub}/entity_default'] = (f'{RES_MAP_REL}/{mapdir}/{sub}/entity_default', data)
    missing = set(wanted) - done
    if missing:
        print('warning: chests not found in --maps:', sorted(missing))
    return out


def build_monster_ai(T, p):
    """MussMuss's NES or PSX monster AI scripts plus the helper abilities/statuses they use."""
    which = p.get('monster_ai', 'pr')
    if which == 'pr':
        return {}
    for t in ('ability', 'condition', 'condition_group', 'function', 'function_group'):
        apply_rows(T[t], load_partial(f'data/oldmod/ai_{t}.csv'))
    files = {}
    for path in sorted(glob.glob(os.path.join(ROOT, 'data', 'oldmod', 'monster_ai', which, '*.json'))):
        name = os.path.splitext(os.path.basename(path))[0]
        with open(path, encoding='utf-8-sig') as fh:
            files[name] = (f'{RES_AI_REL}/{name}', json.load(fh))
    return {'monster_ai': files}


def write_group(mod_dir, group, entries):
    gdir = os.path.join(mod_dir, group)
    keys, values = [], []
    for key, (rel, data) in sorted(entries.items()):
        dest = os.path.join(gdir, rel + '.json')
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, ensure_ascii=False, separators=(',', ':'))
        keys.append(key)
        values.append(rel)
    os.makedirs(os.path.join(gdir, 'keys'), exist_ok=True)
    with open(os.path.join(gdir, 'keys', 'Export.json'), 'w', encoding='utf-8') as fh:
        json.dump({'keys': keys, 'values': values}, fh, indent=2)
    print(f'{group:20s} {len(keys):4d} files')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--export', required=True, help='Magicite export "master" folder')
    ap.add_argument('--profile', required=True)
    ap.add_argument('--out', default=os.path.join(ROOT, 'dist'))
    ap.add_argument('--maps', help='Magicite export folder holding the map_XXXXX groups (for treasure_chests)')
    a = ap.parse_args()

    with open(a.profile, encoding='utf-8') as fh:
        p = json.load(fh)
    src = os.path.join(a.export, MASTER_REL)
    T = {name: Table(os.path.join(src, name + '.csv')) for name in TABLES}

    nes_enemies = load_json('data/nes/enemies.json')
    nes_items = load_json('data/nes/items.json')
    nes_lev = load_json('data/nes/leveling.json')

    build_monsters(T, p, nes_enemies)
    build_equipment(T, p, nes_items)
    build_spells(T, p, nes_items)
    build_leveling(T, p, nes_lev)
    build_items(T, p, nes_items)
    build_encounters(T, p)
    res_groups = build_chests(p, a.maps)
    res_groups.update(build_monster_ai(T, p))

    # Lay out the output like an install: unzip into the game folder (steamapps/common/FINAL FANTASY PR).
    mod_dir = os.path.join(a.out, 'FINAL FANTASY_Data', 'StreamingAssets', 'Magicite', p['mod_name'])
    group_dir = os.path.join(mod_dir, 'master')
    keys, values = [], []
    for name in TABLES:
        rel = f'{MASTER_REL}/{name}'
        n = T[name].write_partial(os.path.join(group_dir, rel + '.csv'))
        if n:
            keys.append(name)
            values.append(rel)
            print(f'{name:20s} {n:4d} rows')
    os.makedirs(os.path.join(group_dir, 'keys'), exist_ok=True)
    # Same file name Magicite's own export uses; only the tables this mod changes are listed.
    with open(os.path.join(group_dir, 'keys', 'Export.json'), 'w', encoding='utf-8') as fh:
        json.dump({'keys': keys, 'values': values}, fh, indent=2)
    for group, entries in sorted(res_groups.items()):
        write_group(mod_dir, group, entries)
    print('wrote', mod_dir)


if __name__ == '__main__':
    sys.exit(main())
