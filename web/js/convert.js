// S2 map -> S1 map tiles, port of s2s1/convert.py (must stay byte-identical).
import { S1Map, mapDims, mod } from "./s1save.js";

export const T_WATER0 = 0, T_WATER3 = 3, T_GRASS0 = 4, T_GRASS1 = 5, T_GRASS2 = 6, T_GRASS3 = 7;
export const T_DESERT0 = 8, T_TUNDRA0 = 11;
export const MINERALS = { none: 0, gold: 1, iron: 2, coal: 3, stone: 4 };
export const DIRS = [[1, 0], [1, 1], [0, 1], [-1, 0], [-1, -1], [0, -1]];
export const PADDING_TERRAIN = { water: T_WATER0, desert: T_DESERT0 + 1, mountain: T_TUNDRA0 };
export const PADDING_HEIGHT = { water: 0, desert: 6, mountain: 18 };

/** Python's round(): half to even. */
export function pyRound(x) {
  const f = Math.floor(x), d = x - f;
  if (d > 0.5) return f + 1;
  if (d < 0.5) return f;
  return f % 2 === 0 ? f : f + 1;
}
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
export const isWater = (t) => t <= T_WATER3;

export function s1Object(kind, variant = 0, size = 6) {
  const v = variant & 7;
  switch (kind) {
    case undefined: case null: case "none": return 0;
    case "tree": return 8 + v;
    case "pine": return 16 + v;
    case "palm": return 24 + (v & 3);
    case "water_tree": return 28 + (v & 3);
    case "stone": return 72 + pyRound((6 - clamp(size, 1, 6)) * 7 / 5);
    case "sandstone": return 80 + (v & 1);
    case "cross": return 82;
    case "stub": return 83;
    case "rock": return 84;
    case "ruin": return 85;
    case "cadaver": return 86 + (v & 1);
    case "water_stone": return 88 + (v & 1);
    case "cactus": return 90 + (v & 1);
    case "dead_tree": return 92;
    default: throw new Error(`unknown S1 object kind ${kind}`);
  }
}

const hex2 = (n) => "0x" + n.toString(16).toUpperCase().padStart(2, "0");

function lookup(table, n) {
  for (const k of [hex2(n), "0x" + n.toString(16).padStart(2, "0"), String(n)]) {
    if (table && Object.prototype.hasOwnProperty.call(table, k)) return table[k];
  }
  return null;
}
const entryS1 = (e) => (e !== null && typeof e === "object" ? e.s1 : e);

/** Neighbour positions of p in direction order (Right, DownRight, Down, Left, UpLeft, Up). */
function neighbours(cols, rows, p) {
  const x = p % cols, y = Math.floor(p / cols);
  return DIRS.map(([dx, dy]) => mod(y + dy, rows) * cols + mod(x + dx, cols));
}

/** |h(a) - h(b)| <= maxSlope for all neighbours; lower peaks then raise pits. */
export function limitSlopes(m, maxSlope = 4, pinned = null) {
  const { cols, rows } = m;
  const N = cols * rows;
  const h = new Int32Array(N);
  for (let p = 0; p < N; p++) h[p] = m.height(p);
  const orig = h.slice();
  const pin = pinned || new Uint8Array(N);
  for (const lower of [true, false]) {
    const work = new Int32Array(N * 8 + 16);   // ring buffer queue
    let head = 0, tail = 0, size = 0;
    const cap = work.length;
    const queued = new Uint8Array(N).fill(1);
    for (let p = 0; p < N; p++) { work[tail] = p; tail = (tail + 1) % cap; size++; }
    while (size) {
      const p = work[head]; head = (head + 1) % cap; size--;
      queued[p] = 0;
      if (pin[p]) continue;
      const ns = neighbours(cols, rows, p);
      let v;
      if (lower) v = Math.min(h[p], Math.min(...ns.map((n) => h[n])) + maxSlope);
      else v = Math.max(h[p], Math.max(...ns.map((n) => h[n])) - maxSlope);
      v = clamp(v, 0, 31);
      if (v !== h[p]) {
        h[p] = v;
        for (const n of ns) {
          if (!queued[n]) { queued[n] = 1; work[tail] = n; tail = (tail + 1) % cap; size++; }
        }
      }
    }
  }
  let changed = 0;
  for (let p = 0; p < N; p++) if (h[p] !== orig[p]) { m.setHeight(p, h[p]); changed++; }
  return changed;
}

/** Uint8Array flag per vertex whose 6 surrounding triangles are all water. */
export function waterVertices(m) {
  const { cols, rows } = m;
  const out = new Uint8Array(cols * rows);
  for (let p = 0; p < cols * rows; p++) {
    const x = p % cols, y = Math.floor(p / cols);
    const P = (dx, dy) => mod(y + dy, rows) * cols + mod(x + dx, cols);
    const L = P(-1, 0), UL = P(-1, -1), U = P(0, -1);
    if ([m.typeUp(p), m.typeDown(p), m.typeDown(L), m.typeUp(UL), m.typeDown(UL), m.typeUp(U)].every(isWater)) out[p] = 1;
  }
  return out;
}

export function chooseSize(s2, requested = "auto") {
  if (requested !== null && requested !== undefined && requested !== "auto") return Math.trunc(Number(requested));
  for (let size = 3; size < 9; size++) {
    const [cols, rows] = mapDims(size);
    if (s2.width <= cols && s2.height <= rows) return size;
  }
  throw new Error(`S2 map ${s2.width}x${s2.height} too large for S1 (max 512x256)`);
}

export function placementOffset(s2, cols, rows, placement) {
  if (placement === null || placement === undefined || placement === "center")
    return [Math.floor((cols - s2.width) / 2), Math.floor((rows - s2.height) / 2)];
  if (placement === "top-left" || placement === "topleft") return [0, 0];
  return [Math.trunc(placement[0]), Math.trunc(placement[1])];
}

export function convert(s2, mapping, size = "auto", placement = "center", padding = "water", paddingHeight = null) {
  size = chooseSize(s2, size);
  const [cols, rows] = mapDims(size);
  const warnings = [];
  if (s2.width > cols || s2.height > rows)
    warnings.push(`S2 map ${s2.width}x${s2.height} larger than S1 ${cols}x${rows}: it gets cropped/wrapped`);
  const [ox, oy] = placementOffset(s2, cols, rows, placement);
  const m = new S1Map(cols, rows);
  const N = cols * rows;
  const toS1 = (x, y) => [mod(x + Math.floor((y + 1) / 2) + ox, cols), mod(y + oy, rows)];

  // ---------- padding
  const padIsName = typeof padding === "string";
  const padT = padIsName ? PADDING_TERRAIN[padding] : Math.trunc(padding);
  if (paddingHeight === null || paddingHeight === undefined)
    paddingHeight = padIsName ? (PADDING_HEIGHT[padding] ?? 0) : 0;
  const inside = new Uint8Array(N);
  const s2x = new Int32Array(N), s2y = new Int32Array(N);
  for (let y = 0; y < s2.height; y++) {
    for (let x = 0; x < s2.width; x++) {
      const [X, Y] = toS1(x, y);
      const p = Y * cols + X;
      inside[p] = 1; s2x[p] = x; s2y[p] = y;
    }
  }
  if (padding !== "water" && padIsName)
    warnings.push(`padding '${padding}' is walkable: the map wraps around, so opposite edges are connected`);

  // ---------- terrain
  const tmap = mapping.terrain || {};
  const tdefault = mapping.terrain_default ?? T_GRASS1;
  const unknown = new Map();
  const s1Terrain = (code) => {
    const e = lookup(tmap, code);
    if (e === null) { unknown.set(code, (unknown.get(code) || 0) + 1); return tdefault; }
    const t = entryS1(e);
    return t === "water" ? -1 : Math.trunc(Number(t));
  };
  const tUp = new Int32Array(N).fill(padT), tDown = new Int32Array(N).fill(padT);
  for (let p = 0; p < N; p++) {
    if (inside[p]) {
      tUp[p] = s1Terrain(s2.terrain1(s2x[p], s2y[p]));
      tDown[p] = s1Terrain(s2.terrain2(s2x[p], s2y[p]));
    } else if (padding === "water") {
      tUp[p] = tDown[p] = -1;
    }
  }
  for (const [code, n] of [...unknown.entries()].sort((a, b) => a[0] - b[0]))
    warnings.push(`unknown S2 terrain ${hex2(code)} on ${n} triangles -> S1 ${tdefault}`);

  const trisAround = (p) => {
    const x = p % cols, y = Math.floor(p / cols);
    const P = (dx, dy) => mod(y + dy, rows) * cols + mod(x + dx, cols);
    const L = P(-1, 0), UL = P(-1, -1), U = P(0, -1);
    return [tUp[p], tDown[p], tDown[L], tUp[UL], tDown[UL], tUp[U]];
  };

  const dist = new Int32Array(N).fill(-1);
  const q = new Int32Array(N);
  let qh = 0, qt = 0;
  for (let p = 0; p < N; p++) {
    if (trisAround(p).some((t) => t >= 0 && !isWater(t))) { dist[p] = 0; q[qt++] = p; }
  }
  while (qh < qt) {
    const p = q[qh++];
    for (const n of neighbours(cols, rows, p)) {
      if (dist[n] < 0) { dist[n] = dist[p] + 1; q[qt++] = n; }
    }
  }
  const depthType = (p) => {
    const d = dist[p];
    if (d < 0) return T_WATER0;
    return d <= 4 ? Math.max(T_WATER0, T_WATER3 - Math.max(0, d - 1)) : T_WATER0;
  };
  for (let p = 0; p < N; p++) {
    if (tUp[p] === -1) tUp[p] = depthType(p);
    if (tDown[p] === -1) tDown[p] = depthType(p);
  }
  if (mapping.beach) {
    const g = [T_GRASS1, T_GRASS2, T_GRASS3];
    for (let p = 0; p < N; p++) {
      if (dist[p] === 0 && trisAround(p).some(isWater)) {
        if (g.includes(tUp[p])) tUp[p] = T_GRASS0;
        if (g.includes(tDown[p])) tDown[p] = T_GRASS0;
      }
    }
  }
  for (let p = 0; p < N; p++) m.setTypes(p, tUp[p], tDown[p]);

  // ---------- heights
  const hcfg = mapping.height || {};
  const hs = s2.blocks.height;
  let hmin = 255, hmax = 0;
  for (const v of hs) { if (v < hmin) hmin = v; if (v > hmax) hmax = v; }
  const baseCfg = hcfg.base ?? "min";
  const base = baseCfg === "min" ? hmin : Math.trunc(Number(baseCfg));
  let scale = hcfg.scale ?? "auto";
  const offset = Math.trunc(Number(hcfg.offset ?? 0));
  if (scale === "auto") {
    scale = 1.25;
    if ((hmax - base) * scale + offset > 31) scale = (31 - offset) / Math.max(1, hmax - base);
  }
  scale = Number(scale);
  const flatten = hcfg.flatten_water ?? true;
  let clipped = 0;
  for (let p = 0; p < N; p++) {
    let h;
    if (inside[p]) {
      h = pyRound((s2.get("height", s2x[p], s2y[p]) - base) * scale) + offset;
      if (h < 0 || h > 31) clipped++;
      h = clamp(h, 0, 31);
    } else {
      h = clamp(Math.trunc(Number(paddingHeight)), 0, 31);
    }
    if (flatten && trisAround(p).every(isWater)) h = 0;
    m.setHeight(p, h);
  }
  if (clipped) warnings.push(`${clipped} heights clipped to 0..31 (scale ${scale.toFixed(2)}, offset ${offset})`);
  const maxSlope = Math.trunc(Number(hcfg.max_slope ?? 4));
  const smoothed = limitSlopes(m, maxSlope, flatten ? waterVertices(m) : null);
  if (smoothed) warnings.push(`${smoothed} vertices adjusted to keep slopes <= ${maxSlope} (S1 limit)`);

  // ---------- objects
  const trees = mapping.trees || {}, env = mapping.environment || {};
  const graniteKind = mapping.granite ?? "stone";
  const ostats = {};
  const bump = (o, k, n = 1) => { o[k] = (o[k] || 0) + n; };
  for (let p = 0; p < N; p++) {
    if (!inside[p]) continue;
    const x = s2x[p], y = s2y[p];
    const t = s2.get("obj_type", x, y), i = s2.get("obj_index", x, y);
    let o = 0;
    if ((t === 0xC4 || t === 0xC5 || t === 0xC6) && (i & 0x30) === 0x30 && (i & 0x0F) <= 0x0D) {
      const species = ((i >> 6) & 3) + (t === 0xC5 ? 4 : 0) + (t === 0xC6 ? 8 : 0);
      const e = trees[String(species)];
      const kind = e ? entryS1(e) : "tree";
      o = s1Object(kind, i & 7);
      bump(ostats, `tree${species}`);
    } else if ((t === 0xCC || t === 0xCD) && i >= 1 && i <= 6) {
      o = s1Object(graniteKind, i, i);
      bump(ostats, "granite");
    } else if (t === 0xC8 || t === 0xC9) {
      const e = lookup(env, i);
      const kind = e ? entryS1(e) : "none";
      o = s1Object(kind, x + y);
      bump(ostats, `env${hex2(i)}`);
    }
    m.setObj(p, o);
  }

  // ---------- resources
  const rcfg = mapping.resources || {};
  const ascale = Number(rcfg.amount_scale ?? 4);
  const fish = Math.trunc(Number(rcfg.fish_amount ?? 4));
  const kinds = [["coal", 0x40, rcfg.coal ?? "coal"], ["iron", 0x48, rcfg.iron ?? "iron"],
    ["gold", 0x50, rcfg.gold ?? "gold"], ["granite", 0x58, rcfg.granite ?? "stone"]];
  const rstats = {};
  for (let p = 0; p < N; p++) {
    if (!inside[p]) continue;
    const r = s2.get("resources", s2x[p], s2y[p]);
    let done = false;
    for (const [name, lo, target] of kinds) {
      if (lo < r && r < lo + 8) {
        const amount = Math.min(31, pyRound((r - lo) * ascale));
        m.setResource(p, MINERALS[target] ?? 0, amount);
        bump(rstats, name, amount);
        done = true;
        break;
      }
    }
    if (!done && r > 0x80 && r < 0x90 && trisAround(p).every(isWater)) {
      m.setResource(p, 0, fish);
      bump(rstats, "fish", fish);
    }
  }

  const hq = s2.hq.map((pos) => (pos ? toS1(pos[0], pos[1]) : null));
  return { map: m, size, offset: [ox, oy], hq, warnings, stats: { objects: ostats, resources: rstats, heightScale: scale, heightBase: base } };
}
