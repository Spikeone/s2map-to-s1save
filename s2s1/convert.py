"""S2 map -> S1 map tiles.

Geometry: S2 stores nodes in rows where odd rows are shifted half a node to
the right. S1 uses a sheared grid on a torus (Down = (x, y+1),
DownRight = (x+1, y+1)). The transform

    X = x + (y + 1) // 2 + ox,   Y = y + oy      (mod cols / rows)

maps S2 SW/SE/E neighbours onto S1 Down/DownRight/Right, so S2 triangle
terrain1 {P,SW,SE} becomes S1 type_up and terrain2 {P,E,SE} becomes type_down.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from .s1save import S1Map, map_dims
from .swd import S2Map

# ---- S1 constants
T_WATER0, T_WATER3 = 0, 3
T_GRASS0, T_GRASS1, T_GRASS2, T_GRASS3 = 4, 5, 6, 7
T_DESERT0, T_DESERT2 = 8, 10
T_TUNDRA0, T_TUNDRA2 = 11, 13
T_SNOW0, T_SNOW1 = 14, 15

MINERALS = {"none": 0, "gold": 1, "iron": 2, "coal": 3, "stone": 4}

# S1 directions as (dx, dy): Right, DownRight, Down, Left, UpLeft, Up
DIRS = [(1, 0), (1, 1), (0, 1), (-1, 0), (-1, -1), (0, -1)]
D_RIGHT, D_DOWN_RIGHT, D_DOWN, D_LEFT, D_UP_LEFT, D_UP = range(6)

PADDING_TERRAIN = {"water": T_WATER0, "desert": T_DESERT0 + 1, "mountain": T_TUNDRA0}
PADDING_HEIGHT = {"water": 0, "desert": 6, "mountain": 18}


def s1_object(kind: str, variant: int = 0, size: int = 6) -> int:
    """S1 map object id for a kind name."""
    v = variant & 7
    if kind in (None, "none"):
        return 0
    if kind == "tree":
        return 8 + v
    if kind == "pine":
        return 16 + v
    if kind == "palm":
        return 24 + (v & 3)
    if kind == "water_tree":
        return 28 + (v & 3)
    if kind == "stone":          # S2 granite size 1..6 -> Stone7 (small) .. Stone0 (full)
        return 72 + round((6 - max(1, min(6, size))) * 7 / 5)
    if kind == "sandstone":
        return 80 + (v & 1)
    if kind == "cross":
        return 82
    if kind == "stub":
        return 83
    if kind == "rock":
        return 84
    if kind == "ruin":
        return 85
    if kind == "cadaver":
        return 86 + (v & 1)
    if kind == "water_stone":
        return 88 + (v & 1)
    if kind == "cactus":
        return 90 + (v & 1)
    if kind == "dead_tree":
        return 92
    raise ValueError(f"unknown S1 object kind {kind!r}")


def limit_slopes(m: S1Map, max_slope: int = 4, pinned=frozenset()) -> int:
    """Make |h(a) - h(b)| <= max_slope for all neighbours (original S1 maps use 4;
    Serflings' shading crashes above 8). Peaks are lowered and pits raised;
    pinned positions keep their height. Returns the number of changed vertices."""
    cols, rows = m.cols, m.rows
    N = cols * rows
    h = [m.height(p) for p in range(N)]
    orig = list(h)

    def nbs(p):
        x, y = p % cols, p // cols
        return [((y + dy) % rows) * cols + (x + dx) % cols for dx, dy in DIRS]

    # two monotone passes (each terminates): lower peaks, then raise pits
    for lower in (True, False):
        work = deque(range(N))
        queued = bytearray([1]) * N
        while work:
            p = work.popleft()
            queued[p] = 0
            if p in pinned:
                continue
            ns = nbs(p)
            if lower:
                v = min(h[p], min(h[n] for n in ns) + max_slope)
            else:
                v = max(h[p], max(h[n] for n in ns) - max_slope)
            v = max(0, min(31, v))
            if v != h[p]:
                h[p] = v
                for n in ns:
                    if not queued[n]:
                        queued[n] = 1
                        work.append(n)
    changed = 0
    for p in range(N):
        if h[p] != orig[p]:
            m.set_height(p, h[p])
            changed += 1
    return changed


def water_vertices(m: S1Map) -> set:
    cols, rows = m.cols, m.rows
    out = set()
    for p in range(cols * rows):
        x, y = p % cols, p // cols
        P = lambda dx, dy: ((y + dy) % rows) * cols + (x + dx) % cols
        L, UL, U = P(-1, 0), P(-1, -1), P(0, -1)
        if all(t <= T_WATER3 for t in (m.type_up(p), m.type_down(p), m.type_down(L),
                                       m.type_up(UL), m.type_down(UL), m.type_up(U))):
            out.add(p)
    return out


def _key(n: int) -> str:
    return f"0x{n:02X}"


def _lookup(table: dict, n: int):
    for k in (_key(n), f"0x{n:02x}", str(n)):
        if k in table:
            return table[k]
    return None


def is_water(t):
    return t <= T_WATER3


@dataclass
class ConvertResult:
    map: S1Map
    size: int
    offset: tuple
    hq: list                  # S1 (x, y) per S2 HQ slot (None if unused)
    warnings: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)


def choose_size(s2: S2Map, requested="auto") -> int:
    if requested not in (None, "auto"):
        return int(requested)
    for size in range(3, 9):
        cols, rows = map_dims(size)
        # sheared S2 rows need width + shear <= cols only per row, so width suffices
        if s2.width <= cols and s2.height <= rows:
            return size
    raise ValueError(f"S2 map {s2.width}x{s2.height} too large for S1 (max 512x256)")


def placement_offset(s2: S2Map, cols, rows, placement) -> tuple:
    if placement in (None, "center"):
        return (cols - s2.width) // 2, (rows - s2.height) // 2
    if placement in ("top-left", "topleft"):
        return 0, 0
    ox, oy = placement
    return int(ox), int(oy)


def convert(s2: S2Map, mapping: dict, size="auto", placement="center",
            padding="water", padding_height=None) -> ConvertResult:
    size = choose_size(s2, size)
    cols, rows = map_dims(size)
    warnings = []
    if s2.width > cols or s2.height > rows:
        warnings.append(f"S2 map {s2.width}x{s2.height} larger than S1 {cols}x{rows}: it gets cropped/wrapped")
    ox, oy = placement_offset(s2, cols, rows, placement)
    m = S1Map(cols, rows)
    N = cols * rows

    def to_s1(x, y):
        return (x + (y + 1) // 2 + ox) % cols, (y + oy) % rows

    # ---------- padding
    pad_t = PADDING_TERRAIN[padding] if isinstance(padding, str) else int(padding)
    if padding_height is None:
        padding_height = PADDING_HEIGHT.get(padding, 0) if isinstance(padding, str) else 0
    inside = bytearray(N)
    s2pos = [None] * N  # S1 pos -> S2 (x, y)
    for y in range(s2.height):
        for x in range(s2.width):
            X, Y = to_s1(x, y)
            p = Y * cols + X
            inside[p] = 1
            s2pos[p] = (x, y)
    if padding != "water" and isinstance(padding, str):
        warnings.append(f"padding '{padding}' is walkable: the map wraps around, so opposite edges are connected")

    # ---------- terrain
    tmap = mapping.get("terrain", {})
    tdefault = mapping.get("terrain_default", T_GRASS1)
    unknown = {}

    def s1_terrain(code):
        e = _lookup(tmap, code)
        if e is None:
            unknown[code] = unknown.get(code, 0) + 1
            return tdefault
        t = e["s1"] if isinstance(e, dict) else e
        return -1 if t == "water" else int(t)   # -1 = water, depth decided later

    t_up = [pad_t] * N
    t_down = [pad_t] * N
    for p in range(N):
        if inside[p]:
            x, y = s2pos[p]
            t_up[p] = s1_terrain(s2.terrain1(x, y))
            t_down[p] = s1_terrain(s2.terrain2(x, y))
        elif padding == "water":
            t_up[p] = t_down[p] = -1
    for code, n in sorted(unknown.items()):
        warnings.append(f"unknown S2 terrain 0x{code:02X} on {n} triangles -> S1 {tdefault}")

    # water depth: distance (in vertices) from any vertex touching land
    def tris_around(p):
        x, y = p % cols, p // cols
        P = lambda dx, dy: ((y + dy) % rows) * cols + (x + dx) % cols
        L, UL, U = P(-1, 0), P(-1, -1), P(0, -1)
        return (t_up[p], t_down[p], t_down[L], t_up[UL], t_down[UL], t_up[U])

    dist = [-1] * N
    q = deque()
    for p in range(N):
        if any(t >= 0 and not is_water(t) for t in tris_around(p)):
            dist[p] = 0
            q.append(p)
    while q:
        p = q.popleft()
        x, y = p % cols, p // cols
        for dx, dy in DIRS:
            n = ((y + dy) % rows) * cols + (x + dx) % cols
            if dist[n] < 0:
                dist[n] = dist[p] + 1
                q.append(n)

    def depth_type(p):
        d = dist[p]
        if d < 0:
            return T_WATER0
        return max(T_WATER0, T_WATER3 - max(0, d - 1)) if d <= 4 else T_WATER0

    for p in range(N):
        if t_up[p] == -1:
            t_up[p] = depth_type(p)
        if t_down[p] == -1:
            t_down[p] = depth_type(p)

    if mapping.get("beach"):
        for p in range(N):
            if dist[p] == 0 and any(is_water(t) for t in tris_around(p)):
                if t_up[p] in (T_GRASS1, T_GRASS2, T_GRASS3):
                    t_up[p] = T_GRASS0
                if t_down[p] in (T_GRASS1, T_GRASS2, T_GRASS3):
                    t_down[p] = T_GRASS0
    for p in range(N):
        m.set_types(p, t_up[p], t_down[p])

    # ---------- heights
    hcfg = mapping.get("height", {})
    hs = s2.blocks["height"]
    base = hcfg.get("base", "min")
    base = min(hs) if base == "min" else int(base)
    hmax = max(hs)
    scale = hcfg.get("scale", "auto")
    offset = int(hcfg.get("offset", 0))
    if scale == "auto":
        scale = 1.25
        if (hmax - base) * scale + offset > 31:
            scale = (31 - offset) / max(1, hmax - base)
    scale = float(scale)
    clipped = 0
    for p in range(N):
        if inside[p]:
            x, y = s2pos[p]
            h = round((s2.get("height", x, y) - base) * scale) + offset
            if h < 0 or h > 31:
                clipped += 1
            h = max(0, min(31, h))
        else:
            h = max(0, min(31, int(padding_height)))
        if hcfg.get("flatten_water", True) and all(is_water(t) for t in tris_around(p)):
            h = 0
        m.set_height(p, h)
    if clipped:
        warnings.append(f"{clipped} heights clipped to 0..31 (scale {scale:.2f}, offset {offset})")
    max_slope = int(hcfg.get("max_slope", 4))
    pinned = water_vertices(m) if hcfg.get("flatten_water", True) else set()
    smoothed = limit_slopes(m, max_slope, pinned)
    if smoothed:
        warnings.append(f"{smoothed} vertices adjusted to keep slopes <= {max_slope} (S1 limit)")

    # ---------- objects
    trees = mapping.get("trees", {})
    env = mapping.get("environment", {})
    granite_kind = mapping.get("granite", "stone")
    ostats = {}
    for p in range(N):
        if not inside[p]:
            continue
        x, y = s2pos[p]
        t = s2.get("obj_type", x, y)
        i = s2.get("obj_index", x, y)
        o = 0
        if t in (0xC4, 0xC5, 0xC6) and (i & 0x30) == 0x30 and (i & 0x0F) <= 0x0D:
            species = ((i >> 6) & 3) + (4 if t == 0xC5 else 0) + (8 if t == 0xC6 else 0)
            e = trees.get(str(species))
            kind = (e["s1"] if isinstance(e, dict) else e) if e else "tree"
            o = s1_object(kind, variant=i & 7)
            ostats[f"tree{species}"] = ostats.get(f"tree{species}", 0) + 1
        elif t in (0xCC, 0xCD) and 1 <= i <= 6:
            o = s1_object(granite_kind, variant=i, size=i)
            ostats["granite"] = ostats.get("granite", 0) + 1
        elif t in (0xC8, 0xC9):
            e = _lookup(env, i)
            kind = (e["s1"] if isinstance(e, dict) else e) if e else "none"
            o = s1_object(kind, variant=x + y)
            ostats[f"env{_key(i)}"] = ostats.get(f"env{_key(i)}", 0) + 1
        m.set_obj(p, o)

    # ---------- resources
    rcfg = mapping.get("resources", {})
    ascale = float(rcfg.get("amount_scale", 4))
    fish = int(rcfg.get("fish_amount", 4))
    kinds = {"coal": (0x40, rcfg.get("coal", "coal")), "iron": (0x48, rcfg.get("iron", "iron")),
             "gold": (0x50, rcfg.get("gold", "gold")), "granite": (0x58, rcfg.get("granite", "stone"))}
    rstats = {}
    for p in range(N):
        if not inside[p]:
            continue
        x, y = s2pos[p]
        r = s2.get("resources", x, y)
        for name, (lo, target) in kinds.items():
            if lo < r < lo + 8:
                amount = min(31, round((r - lo) * ascale))
                m.set_resource(p, MINERALS.get(target, 0), amount)
                rstats[name] = rstats.get(name, 0) + amount
                break
        else:
            if 0x80 < r < 0x90 and all(is_water(t) for t in tris_around(p)):
                m.set_resource(p, 0, fish)
                rstats["fish"] = rstats.get("fish", 0) + fish

    hq = [to_s1(*pos) if pos else None for pos in s2.hq]
    return ConvertResult(m, size, (ox, oy), hq, warnings,
                         {"objects": ostats, "resources": rstats, "height_scale": scale, "height_base": base})
