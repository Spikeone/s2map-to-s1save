"""Build a complete S1 savegame from a converted map and a game setup.

Header and player records come from a template save made by Serflings at
game start (templates/serflings/FRESH_2.DS: free game, 4 players, before
castle placement). Everything that depends on the map or on the castles is
recomputed; the castle structures replicate what Serflings/S1 creates when a
castle is placed (verified against templates/serflings/CASTLE.DS).
"""
from __future__ import annotations

import copy
import struct
from dataclasses import dataclass, field

from .convert import ConvertResult, DIRS, T_GRASS1, limit_slopes, water_vertices
from .s1save import (H_MAP_SIZE, H_MAX_BUILDING, H_MAX_FLAG, H_MAX_INVENTORY, H_MAX_SERF, H_TICK,
                     PLAYER_SIZE, S1Save, geometry_header, map_dims, put16, put32, u16)

RESOURCES = [
    "fish", "pig", "meat", "wheat", "flour", "bread", "lumber", "plank", "boat", "stone",
    "iron_ore", "steel", "coal", "gold_ore", "gold_bar", "shovel", "hammer", "rod", "cleaver",
    "scythe", "axe", "saw", "pick", "pincer", "sword", "shield",
]
R = {n: i for i, n in enumerate(RESOURCES)}

SERF_TYPES = [
    "transporter", "sailor", "digger", "builder", "transporter_inventory", "lumberjack",
    "sawmiller", "stonecutter", "forester", "miner", "smelter", "fisher", "pig_farmer",
    "butcher", "farmer", "miller", "baker", "boat_builder", "toolmaker", "weapon_smith",
    "geologist", "generic", "knight0", "knight1", "knight2", "knight3", "knight4",
]
ST = {n: i for i, n in enumerate(SERF_TYPES)}

# tools needed to make a generic serf into a specialist (original rules)
SERF_TOOLS = {
    "toolmaker": ("hammer", "saw"), "lumberjack": ("axe",), "sawmiller": ("saw",),
    "stonecutter": ("pick",), "digger": ("shovel",), "builder": ("hammer",), "fisher": ("rod",),
    "geologist": ("hammer",), "miner": ("pick",), "forester": (), "smelter": (),
    "pig_farmer": (), "butcher": ("cleaver",), "farmer": ("scythe",), "miller": (), "baker": (),
    "boat_builder": ("hammer",), "weapon_smith": ("hammer", "pincer"), "sailor": (),
    "knight0": ("sword", "shield"),
}

# serfs S1 creates in a new castle, in creation order (index order in the save)
DEFAULT_SERFS = [
    ("generic", 5), ("knight0", 3), ("toolmaker", 1), ("lumberjack", 1), ("sawmiller", 1),
    ("stonecutter", 1), ("digger", 1), ("builder", 1), ("fisher", 1), ("geologist", 2), ("miner", 2),
]

# S1 supplies templates (stock before serfs/emergency reserve), from the original game
SUPPLY_TEMPLATES = [
    [0, 0, 0, 0, 0, 0, 0, 7, 0, 2, 0, 0, 0, 0, 0, 1, 6, 1, 0, 0, 1, 2, 3, 0, 10, 10],
    [2, 1, 1, 3, 2, 1, 0, 25, 1, 8, 4, 3, 8, 2, 1, 3, 12, 2, 1, 1, 2, 3, 4, 1, 30, 30],
    [3, 2, 2, 10, 3, 1, 0, 40, 2, 20, 12, 8, 20, 4, 2, 5, 20, 3, 1, 2, 3, 4, 6, 2, 60, 60],
    [8, 4, 6, 20, 7, 5, 3, 80, 5, 40, 20, 40, 50, 8, 4, 10, 30, 5, 2, 4, 6, 6, 12, 4, 100, 100],
    [30, 10, 30, 50, 10, 30, 10, 200, 10, 100, 30, 150, 100, 10, 5, 20, 50, 10, 5, 10, 20, 20, 50, 10, 200, 200],
]

# header fields (u16) besides those in s1save
H_REGIONS = 120
H_MAP_SIZE2 = 136
H_SETUP_FACE, H_SETUP_INTEL, H_SETUP_SUPPLIES, H_SETUP_REPRO = 144, 148, 152, 156
H_HUMAN_SUPPLIES, H_HUMAN_REPRO = 160, 162
H_SERFS_LEFT = 176
H_FREE_SERFS = 182
H_GOLD_DEPOSIT = 184
H_SIZE_TABLE = 192
H_MAX_BUILDING2, H_MAX_FLAG2 = 194, 196
H_SERFS_PER_PLAYER = 198
H_GOLD_MORALE = 200
H_COL_MASK = 206
SIZE_TABLE = [16, 30, 55, 90, 150, 220, 350, 500, 730, 1000, 1380]

# player record offsets
P_SERF_COUNT = 70
P_INDEX = 128
P_FLAGS = 130
P_BUILD = 131
P_CASTLE_X, P_CASTLE_Y = 380, 382
P_CASTLE_BUILDING, P_CASTLE_FLAG, P_CASTLE_INVENTORY = 388, 390, 392
P_LAND = 402
P_BUILDING_SCORE, P_MILITARY_SCORE = 406, 410
P_LAST_TICK = 414
P_REPRO_COUNTER, P_REPRO_RESET = 416, 418
P_SUPPLIES, P_NO_CASTLE, P_RESERVE_PLANKS, P_RESERVE_STONE, P_EMERGENCY = 482, 483, 484, 485, 494
P_AI_PHASE, P_AI_COUNTDOWN = 564, 566   # Serflings player fields ay / az

CASTLE_RADIUS = 8
CASTLE_SCORE = 20


def supplies_stock(level: int) -> list:
    """Castle stock for a supplies level 0..40+, exactly as S1 interpolates it."""
    level = max(0, int(level))
    if level < 40:
        lo, step = divmod(level, 10)
        t1, t2 = SUPPLY_TEMPLATES[lo], SUPPLY_TEMPLATES[lo + 1]
    else:
        t1 = t2 = SUPPLY_TEMPLATES[4]
        step = level - 40
    out = []
    for a, b in zip(t1, t2):
        n = (b - a) * (step * 6554)
        out.append(a + (n >> 16) + (1 if (n & 0xFFFF) >= 0x8000 else 0))
    return out


def hex_dist(dx, dy):
    return max(abs(dx), abs(dy), abs(dx - dy))


@dataclass
class PlayerSetup:
    index: int
    human: bool = False
    hq_slot: int = 0
    face: int = 0
    supplies: int = 20
    intelligence: int = 20
    reproduction: int = 30
    wares: dict = field(default_factory=dict)
    serfs: list | None = None   # [(type, count)] or None for the S1 default


@dataclass
class CastlePlan:
    player: PlayerSetup
    pos: tuple                  # S1 (x, y) of the castle
    stock: list = None          # final 26 resource counts
    reserve: tuple = (0, 0)     # emergency planks, stone
    serfs: list = None          # serf type names in creation order


class BuildError(Exception):
    pass


def players_from_config(cfg: dict) -> list:
    out = []
    for i, p in enumerate(cfg.get("players", [])[:4]):
        if not p.get("enabled", True):
            continue
        serfs = p.get("serfs")
        if isinstance(serfs, dict):
            serfs = list(serfs.items())
        out.append(PlayerSetup(i, bool(p.get("human", i == 0)), int(p.get("hq_slot", i)), int(p.get("face", 0 if i == 0 else i)),
                               int(p.get("supplies", 20)), int(p.get("intelligence", 20)), int(p.get("reproduction", 30)),
                               dict(p.get("wares") or {}), serfs))
    if not out:
        raise BuildError("no enabled players")
    if not any(p.human for p in out):
        pass  # computer-only game is allowed
    return out


def plan_castle(p: PlayerSetup, pos, consume_tools=True) -> CastlePlan:
    stock = supplies_stock(p.supplies)
    # emergency reserve (taken out of the castle, given back by the emergency program)
    planks = min(7, stock[R["plank"]])
    stone = min(2, stock[R["stone"]])
    stock[R["plank"]] -= planks
    stock[R["stone"]] -= stone
    wanted = p.serfs if p.serfs is not None else DEFAULT_SERFS
    serfs = []
    for name, count in wanted:
        if name not in ST:
            raise BuildError(f"unknown serf type {name!r}")
        for _ in range(int(count)):
            tools = SERF_TOOLS.get(name, ())
            if consume_tools and tools:
                if all(stock[R[t]] > 0 for t in tools):
                    for t in tools:
                        stock[R[t]] -= 1
                    serfs.append(name)
                else:
                    serfs.append("generic")   # S1: stays generic without tool
            else:
                serfs.append(name)
    for name, n in p.wares.items():
        if name not in R:
            raise BuildError(f"unknown ware {name!r}")
        stock[R[name]] = max(0, min(65535, int(n)))
    return CastlePlan(p, pos, stock, (planks, stone), serfs)


def _neighbours(m, x, y):
    return [((x + dx) % m.cols, (y + dy) % m.rows) for dx, dy in DIRS]


def prepare_castle_site(m, x, y, warnings, player):
    """Clear objects, make terrain buildable and level the castle site."""
    flag = ((x + 1) % m.cols, (y + 1) % m.rows)
    site = [(x, y)] + _neighbours(m, x, y)
    clear = set(site) | set(_neighbours(m, *flag))
    removed = 0
    for cx, cy in clear:
        p = m.pos(cx, cy)
        if m.obj(p):
            m.set_obj(p, 0)
            m.set_resource(p, 0, 0)
            removed += 1
    if removed:
        warnings.append(f"player {player}: removed {removed} objects at the castle site ({x},{y})")
    # the 6 triangles around castle and flag must be buildable land (grass)
    fixed = 0
    for px, py in ((x, y), flag):
        P = lambda dx, dy: m.pos(px + dx, py + dy)
        tris = [(P(0, 0), "u"), (P(0, 0), "d"), (P(-1, 0), "d"), (P(-1, -1), "u"), (P(-1, -1), "d"), (P(0, -1), "u")]
        for p, which in tris:
            up, down = m.type_up(p), m.type_down(p)
            t = up if which == "u" else down
            if not 4 <= t <= 7:
                if which == "u":
                    m.set_types(p, T_GRASS1, down)
                else:
                    m.set_types(p, up, T_GRASS1)
                fixed += 1
    if fixed:
        warnings.append(f"player {player}: {fixed} non-grass triangles at the castle site turned into grass")
    hs = [m.height(m.pos(cx, cy)) for cx, cy in site]
    h = round(sum(hs) / len(hs))
    if max(hs) - min(hs) > 4:
        warnings.append(f"player {player}: castle site heights {min(hs)}..{max(hs)} levelled to {h}")
    for cx, cy in site:
        m.set_height(m.pos(cx, cy), h)


def _absent_player_record():
    r = bytearray(PLAYER_SIZE)
    put16(r, P_INDEX, 0xFFFF)
    r[517] = 4
    return r


def build_save(template: S1Save, conv: ConvertResult, players: list, place_castles=True,
               consume_tools=True, max_slope=4) -> tuple:
    """Returns (S1Save, warnings)."""
    warnings = list(conv.warnings)
    s = copy.deepcopy(template)
    m = conv.map
    size = conv.size
    cols, rows = map_dims(size)
    s.map = m

    # ---- castles
    plans = []
    if place_castles:
        used = set()
        for p in players:
            if p.hq_slot in used:
                raise BuildError(f"HQ slot {p.hq_slot} used twice")
            used.add(p.hq_slot)
            pos = conv.hq[p.hq_slot] if 0 <= p.hq_slot < len(conv.hq) else None
            if pos is None:
                raise BuildError(f"player {p.index}: S2 map has no HQ in slot {p.hq_slot}")
            plans.append(plan_castle(p, pos, consume_tools))
        for a in plans:
            for b in plans:
                if a is not b and a.player.index < b.player.index:
                    d = hex_dist(((a.pos[0] - b.pos[0]) + cols // 2) % cols - cols // 2,
                                 ((a.pos[1] - b.pos[1]) + rows // 2) % rows - rows // 2)
                    if d <= 2 * CASTLE_RADIUS:
                        warnings.append(f"castles of players {a.player.index} and {b.player.index} are only {d} apart; their land overlaps")
        pins = water_vertices(m)
        for c in plans:
            prepare_castle_site(m, *c.pos, warnings, c.player.index)
            x, y = c.pos
            pins |= {m.pos(x, y)} | {m.pos(nx, ny) for nx, ny in _neighbours(m, x, y)}
        limit_slopes(m, max_slope, pins)

    # ---- object tables: index 0 entries are kept from the template (dummies)
    serf_t = {0: s.tables["serf"][0]} if 0 in s.tables["serf"] else {0: bytearray(16)}
    flag_t = {0: s.tables["flag"][0]} if 0 in s.tables["flag"] else {0: bytearray(70)}
    bld_t = {0: s.tables["building"][0]} if 0 in s.tables["building"] else {0: bytearray(18)}
    inv_t = {}
    tick = u16(s.header, H_TICK)
    owner_dist = {}
    serf_counts = {}

    # temporary save object with the new geometry, for position encoding
    s.header[0:68] = geometry_header(size)
    put16(s.header, H_MAP_SIZE, size)

    for k, c in enumerate(plans):
        pi = c.player.index
        bi = fi = k + 1
        ii = k
        x, y = c.pos
        fx, fy = (x + 1) % cols, (y + 1) % rows
        saved = s.pos_to_saved(x, y)
        # building
        b = bytearray(18)
        put32(b, 0, saved)
        b[4] = (24 << 2) | pi
        b[5] = 0x50                     # active | holder
        put16(b, 6, fi)
        b[8] = b[9] = 0xFF              # has inventory
        put32(b, 14, ii * 120)
        bld_t[bi] = b
        # flag
        f = bytearray(70)
        f[3] = pi << 6
        f[4] = 0x40                     # building connected
        put32(f, 36 + 4 * 4, bi * 18)   # UpLeft -> building
        f[66] = 0xC0                    # inventory building, accepts serfs
        f[68] = 0x80                    # accepts resources
        flag_t[fi] = f
        # map
        p = m.pos(x, y)
        m.set_obj(p, 4)
        m.set_obj_index(p, bi)
        m.set_paths(p, 1 << 1)          # path DownRight
        m.a[4 * p] |= 0x40
        q = m.pos(fx, fy)
        m.set_obj(q, 1)
        m.set_obj_index(q, fi)
        m.set_paths(q, 1 << 4)          # path UpLeft
        m.a[4 * q] |= 0x80
        # serfs
        idle_last = {}
        counts = [0] * 27
        generic = 0
        knights = 0

        def add_serf(tname, state, t, counter=0):
            si = len(serf_t)
            r = bytearray(16)
            r[0] = (ST[tname] << 2) | pi
            put16(r, 2, counter)
            put32(r, 4, saved)
            put16(r, 8, t & 0xFFFF)
            r[10] = state
            if state == 1:
                put16(r, 14, ii)
            serf_t[si] = r
            return si

        add_serf("transporter_inventory", 12, tick)
        counts[ST["transporter"]] += 1   # counted as transporter by S1
        kn = 0
        for tname in c.serfs:
            if tname.startswith("knight"):
                si = add_serf(tname, 1, tick, max(0, 5384 - 8 * kn))
                kn += 1
                knights += 1 + int(tname[-1])
            else:
                si = add_serf(tname, 1, tick)
            idle_last[ST[tname]] = si
            counts[ST[tname]] += 1
            if tname == "generic":
                generic += 1
        serf_counts[pi] = counts
        # inventory
        inv = bytearray(120)
        inv[0] = pi
        put16(inv, 2, fi)
        put16(inv, 4, bi)
        for j, n in enumerate(c.stock):
            put16(inv, 6 + 2 * j, n)
        put16(inv, 64, generic)
        for t, si in idle_last.items():
            put16(inv, 66 + 2 * t, si)
        inv_t[ii] = inv
        c.military = knights
        c.indices = (bi, fi, ii)

    # ---- land ownership (hex disk of radius 8 around each castle, nearest castle wins)
    land = {c.player.index: 0 for c in plans}
    if plans:
        for p in range(cols * rows):
            m.set_owner(p, None)
        for c in plans:
            x, y = c.pos
            for dy in range(-CASTLE_RADIUS, CASTLE_RADIUS + 1):
                for dx in range(-CASTLE_RADIUS, CASTLE_RADIUS + 1):
                    d = hex_dist(dx, dy)
                    if d > CASTLE_RADIUS:
                        continue
                    p = m.pos(x + dx, y + dy)
                    best = owner_dist.get(p)
                    if best is None or d < best[0]:
                        owner_dist[p] = (d, c.player.index)
        for p, (_, pi) in owner_dist.items():
            m.set_owner(p, pi)
            land[pi] += 1

    s.tables = {"serf": serf_t, "flag": flag_t, "building": bld_t, "inventory": inv_t}
    s.max_index = {"serf": len(serf_t), "flag": len(flag_t), "building": len(bld_t), "inventory": len(inv_t)}

    # ---- header
    h = s.header
    N = cols * rows
    regions = N // 1024
    z = regions * 500
    per_player = z >> 3
    active = len(players)
    put16(h, H_REGIONS, regions)
    put16(h, H_MAP_SIZE2, size)
    put16(h, H_SERFS_LEFT, z - s.max_index["serf"])
    put16(h, H_FREE_SERFS, max(0, z - per_player * active))
    gold = sum(m.amount(p) for p in range(N) if m.mineral(p) == 1 and m.obj(p) not in (1, 2, 3, 4))
    put16(h, H_GOLD_DEPOSIT, min(gold, 0xFFFF))
    put16(h, H_SIZE_TABLE, SIZE_TABLE[size - 1] if size <= len(SIZE_TABLE) else SIZE_TABLE[-1])
    put16(h, H_SERFS_PER_PLAYER, per_player)
    put16(h, H_GOLD_MORALE, active * 10240)
    put16(h, H_COL_MASK, (cols - 1) * 4)
    put16(h, H_MAX_FLAG, s.max_index["flag"])
    put16(h, H_MAX_BUILDING, s.max_index["building"])
    put16(h, H_MAX_SERF, s.max_index["serf"])
    put16(h, H_MAX_INVENTORY, s.max_index["inventory"])
    put16(h, H_MAX_BUILDING2, s.max_index["building"])
    put16(h, H_MAX_FLAG2, s.max_index["flag"])
    put16(h, 98, 0)  # flag search counter (all flags have search_num 0)
    for i in range(4):
        h[H_SETUP_FACE + i] = h[H_SETUP_INTEL + i] = h[H_SETUP_SUPPLIES + i] = h[H_SETUP_REPRO + i] = 0
    for p in players:
        if p.human:
            if p.index == 0:
                put16(h, H_HUMAN_SUPPLIES, p.supplies)
                put16(h, H_HUMAN_REPRO, p.reproduction)
        else:
            h[H_SETUP_FACE + p.index] = p.face
            h[H_SETUP_INTEL + p.index] = p.intelligence
        h[H_SETUP_SUPPLIES + p.index] = p.supplies if not (p.human and p.index == 0) else 0
        h[H_SETUP_REPRO + p.index] = p.reproduction if not (p.human and p.index == 0) else 0

    # ---- players
    by_index = {p.index: p for p in players}
    plan_by = {c.player.index: c for c in plans}
    new_players = []
    for i in range(4):
        if i not in by_index:
            new_players.append(_absent_player_record())
            continue
        p = by_index[i]
        r = bytearray(template.players[i]) if u16(template.players[i], P_INDEX) != 0xFFFF else bytearray(template.players[1])
        put16(r, P_INDEX, i)
        flags = 0x40 | (0 if p.human else 0x80)
        r[P_FLAGS] = flags
        r[P_BUILD] = 0x04
        r[P_SUPPLIES] = max(0, min(255, p.supplies))
        r[P_NO_CASTLE] = 1
        reset = max(0, (60 - p.reproduction)) * 50
        put16(r, P_REPRO_RESET, reset)
        put16(r, P_REPRO_COUNTER, reset)
        c = plan_by.get(i)
        if c:
            bi, fi, ii = c.indices
            for t, n in enumerate(serf_counts[i]):
                put16(r, P_SERF_COUNT + 2 * t, n)
            r[P_FLAGS] |= 0x01
            if p.human:
                r[P_BUILD] |= 0x02          # as after a human placed the castle
            else:
                r[P_BUILD] |= 0x08          # as after the AI placed its castle
                # AI state machine: phase 1 ("castle built", countdown 24) instead of
                # phase 0 ("search castle site") - otherwise the AI never starts
                put16(r, P_AI_PHASE, 1)
                put16(r, P_AI_COUNTDOWN, 24)
            put16(r, P_CASTLE_X, c.pos[0])
            put16(r, P_CASTLE_Y, c.pos[1])
            put16(r, 384, 0)
            put16(r, 386, 7)
            put16(r, P_CASTLE_BUILDING, bi)
            put16(r, P_CASTLE_FLAG, fi)
            put16(r, P_CASTLE_INVENTORY, ii)
            put32(r, P_LAND, land[i])
            put32(r, P_BUILDING_SCORE, CASTLE_SCORE)
            put32(r, P_MILITARY_SCORE, c.military)
            put16(r, P_LAST_TICK, tick)
            r[P_NO_CASTLE] = 0
            r[P_RESERVE_PLANKS], r[P_RESERVE_STONE] = c.reserve
            r[P_EMERGENCY] = 1
        new_players.append(r)
    s.players = new_players
    return s, warnings
