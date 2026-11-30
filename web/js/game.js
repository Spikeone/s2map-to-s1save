// Build the complete S1 savegame, port of s2s1/game.py (must stay byte-identical).
import { DIRS, T_GRASS1, limitSlopes, waterVertices, pyRound } from "./convert.js";
import { H, PLAYER_SIZE, S1Save, geometryHeader, mapDims, mod, put16, put32, u16 } from "./s1save.js";

export const RESOURCES = ["fish", "pig", "meat", "wheat", "flour", "bread", "lumber", "plank", "boat", "stone",
  "iron_ore", "steel", "coal", "gold_ore", "gold_bar", "shovel", "hammer", "rod", "cleaver",
  "scythe", "axe", "saw", "pick", "pincer", "sword", "shield"];
export const R = Object.fromEntries(RESOURCES.map((n, i) => [n, i]));

export const SERF_TYPES = ["transporter", "sailor", "digger", "builder", "transporter_inventory", "lumberjack",
  "sawmiller", "stonecutter", "forester", "miner", "smelter", "fisher", "pig_farmer",
  "butcher", "farmer", "miller", "baker", "boat_builder", "toolmaker", "weapon_smith",
  "geologist", "generic", "knight0", "knight1", "knight2", "knight3", "knight4"];
export const ST = Object.fromEntries(SERF_TYPES.map((n, i) => [n, i]));

export const SERF_TOOLS = {
  toolmaker: ["hammer", "saw"], lumberjack: ["axe"], sawmiller: ["saw"], stonecutter: ["pick"],
  digger: ["shovel"], builder: ["hammer"], fisher: ["rod"], geologist: ["hammer"], miner: ["pick"],
  forester: [], smelter: [], pig_farmer: [], butcher: ["cleaver"], farmer: ["scythe"], miller: [],
  baker: [], boat_builder: ["hammer"], weapon_smith: ["hammer", "pincer"], sailor: [],
  knight0: ["sword", "shield"],
};

export const DEFAULT_SERFS = [["generic", 5], ["knight0", 3], ["toolmaker", 1], ["lumberjack", 1],
  ["sawmiller", 1], ["stonecutter", 1], ["digger", 1], ["builder", 1], ["fisher", 1],
  ["geologist", 2], ["miner", 2]];

export const SUPPLY_TEMPLATES = [
  [0, 0, 0, 0, 0, 0, 0, 7, 0, 2, 0, 0, 0, 0, 0, 1, 6, 1, 0, 0, 1, 2, 3, 0, 10, 10],
  [2, 1, 1, 3, 2, 1, 0, 25, 1, 8, 4, 3, 8, 2, 1, 3, 12, 2, 1, 1, 2, 3, 4, 1, 30, 30],
  [3, 2, 2, 10, 3, 1, 0, 40, 2, 20, 12, 8, 20, 4, 2, 5, 20, 3, 1, 2, 3, 4, 6, 2, 60, 60],
  [8, 4, 6, 20, 7, 5, 3, 80, 5, 40, 20, 40, 50, 8, 4, 10, 30, 5, 2, 4, 6, 6, 12, 4, 100, 100],
  [30, 10, 30, 50, 10, 30, 10, 200, 10, 100, 30, 150, 100, 10, 5, 20, 50, 10, 5, 10, 20, 20, 50, 10, 200, 200],
];

const HD = {
  REGIONS: 120, MAP_SIZE2: 136, SETUP_FACE: 144, SETUP_INTEL: 148, SETUP_SUPPLIES: 152, SETUP_REPRO: 156,
  HUMAN_SUPPLIES: 160, HUMAN_REPRO: 162, SERFS_LEFT: 176, FREE_SERFS: 182, GOLD_DEPOSIT: 184,
  SIZE_TABLE: 192, MAX_BUILDING2: 194, MAX_FLAG2: 196, SERFS_PER_PLAYER: 198, GOLD_MORALE: 200, COL_MASK: 206,
};
const SIZE_TABLE = [16, 30, 55, 90, 150, 220, 350, 500, 730, 1000, 1380];
const P = {
  SERF_COUNT: 70, INDEX: 128, FLAGS: 130, BUILD: 131, CASTLE_X: 380, CASTLE_Y: 382,
  CASTLE_BUILDING: 388, CASTLE_FLAG: 390, CASTLE_INVENTORY: 392, LAND: 402, BUILDING_SCORE: 406,
  MILITARY_SCORE: 410, LAST_TICK: 414, REPRO_COUNTER: 416, REPRO_RESET: 418, SUPPLIES: 482,
  NO_CASTLE: 483, RESERVE_PLANKS: 484, RESERVE_STONE: 485, EMERGENCY: 494, AI_PHASE: 564, AI_COUNTDOWN: 566,
};
const CASTLE_RADIUS = 8, CASTLE_SCORE = 20;

export class BuildError extends Error {}

export function suppliesStock(level) {
  level = Math.max(0, Math.trunc(level));
  let t1, t2, step;
  if (level < 40) {
    const lo = Math.floor(level / 10);
    step = level % 10;
    t1 = SUPPLY_TEMPLATES[lo]; t2 = SUPPLY_TEMPLATES[lo + 1];
  } else {
    t1 = t2 = SUPPLY_TEMPLATES[4];
    step = level - 40;
  }
  return t1.map((a, i) => {
    const n = (t2[i] - a) * (step * 6554);
    return a + Math.floor(n / 65536) + ((n & 0xFFFF) >= 0x8000 ? 1 : 0);
  });
}

export const hexDist = (dx, dy) => Math.max(Math.abs(dx), Math.abs(dy), Math.abs(dx - dy));

export function playersFromConfig(cfg) {
  const out = [];
  (cfg.players || []).slice(0, 4).forEach((p, i) => {
    if (!(p.enabled ?? true)) return;
    let serfs = p.serfs ?? null;
    if (serfs && !Array.isArray(serfs)) serfs = Object.entries(serfs);
    out.push({
      index: i, human: Boolean(p.human ?? i === 0), hqSlot: Math.trunc(p.hq_slot ?? i),
      face: Math.trunc(p.face ?? (i === 0 ? 0 : i)), supplies: Math.trunc(p.supplies ?? 20),
      intelligence: Math.trunc(p.intelligence ?? 20), reproduction: Math.trunc(p.reproduction ?? 30),
      wares: { ...(p.wares || {}) }, serfs,
    });
  });
  if (!out.length) throw new BuildError("no enabled players");
  return out;
}

export function planCastle(p, pos, consumeTools = true) {
  const stock = suppliesStock(p.supplies);
  const planks = Math.min(7, stock[R.plank]);
  const stone = Math.min(2, stock[R.stone]);
  stock[R.plank] -= planks;
  stock[R.stone] -= stone;
  const wanted = p.serfs ?? DEFAULT_SERFS;
  const serfs = [];
  for (const [name, count] of wanted) {
    if (!(name in ST)) throw new BuildError(`unknown serf type ${name}`);
    for (let k = 0; k < Math.trunc(count); k++) {
      const tools = SERF_TOOLS[name] || [];
      if (consumeTools && tools.length) {
        if (tools.every((t) => stock[R[t]] > 0)) {
          for (const t of tools) stock[R[t]] -= 1;
          serfs.push(name);
        } else serfs.push("generic");
      } else serfs.push(name);
    }
  }
  for (const [name, n] of Object.entries(p.wares || {})) {
    if (!(name in R)) throw new BuildError(`unknown ware ${name}`);
    stock[R[name]] = Math.max(0, Math.min(65535, Math.trunc(n)));
  }
  return { player: p, pos, stock, reserve: [planks, stone], serfs };
}

const nbs = (m, x, y) => DIRS.map(([dx, dy]) => [mod(x + dx, m.cols), mod(y + dy, m.rows)]);

function prepareCastleSite(m, x, y, warnings, player) {
  const flag = [mod(x + 1, m.cols), mod(y + 1, m.rows)];
  const site = [[x, y], ...nbs(m, x, y)];
  const clear = new Set([...site, ...nbs(m, flag[0], flag[1])].map(([cx, cy]) => m.pos(cx, cy)));
  let removed = 0;
  for (const p of clear) {
    if (m.obj(p)) { m.setObj(p, 0); m.setResource(p, 0, 0); removed++; }
  }
  if (removed) warnings.push(`player ${player}: removed ${removed} objects at the castle site (${x},${y})`);
  let fixed = 0;
  for (const [px, py] of [[x, y], flag]) {
    const Pp = (dx, dy) => m.pos(px + dx, py + dy);
    const tris = [[Pp(0, 0), "u"], [Pp(0, 0), "d"], [Pp(-1, 0), "d"], [Pp(-1, -1), "u"], [Pp(-1, -1), "d"], [Pp(0, -1), "u"]];
    for (const [p, which] of tris) {
      const up = m.typeUp(p), down = m.typeDown(p);
      const t = which === "u" ? up : down;
      if (!(t >= 4 && t <= 7)) {
        if (which === "u") m.setTypes(p, T_GRASS1, down); else m.setTypes(p, up, T_GRASS1);
        fixed++;
      }
    }
  }
  if (fixed) warnings.push(`player ${player}: ${fixed} non-grass triangles at the castle site turned into grass`);
  const hs = site.map(([cx, cy]) => m.height(m.pos(cx, cy)));
  const h = pyRound(hs.reduce((a, b) => a + b, 0) / hs.length);
  if (Math.max(...hs) - Math.min(...hs) > 4)
    warnings.push(`player ${player}: castle site heights ${Math.min(...hs)}..${Math.max(...hs)} levelled to ${h}`);
  for (const [cx, cy] of site) m.setHeight(m.pos(cx, cy), h);
}

function absentPlayerRecord() {
  const r = new Uint8Array(PLAYER_SIZE);
  put16(r, P.INDEX, 0xFFFF);
  r[517] = 4;
  return r;
}

export function buildSave(template, conv, players, placeCastles = true, consumeTools = true, maxSlope = 4) {
  const warnings = [...conv.warnings];
  const m = conv.map;
  const size = conv.size;
  const [cols, rows] = mapDims(size);
  const header = template.header.slice();
  const s = new S1Save(header, template.players.map((p) => p.slice()), m, {}, {});

  const plans = [];
  if (placeCastles) {
    const used = new Set();
    for (const p of players) {
      if (used.has(p.hqSlot)) throw new BuildError(`HQ slot ${p.hqSlot} used twice`);
      used.add(p.hqSlot);
      const pos = p.hqSlot >= 0 && p.hqSlot < conv.hq.length ? conv.hq[p.hqSlot] : null;
      if (!pos) throw new BuildError(`player ${p.index}: S2 map has no HQ in slot ${p.hqSlot}`);
      plans.push(planCastle(p, pos, consumeTools));
    }
    for (const a of plans) for (const b of plans) {
      if (a !== b && a.player.index < b.player.index) {
        const d = hexDist(mod(a.pos[0] - b.pos[0] + Math.floor(cols / 2), cols) - Math.floor(cols / 2),
          mod(a.pos[1] - b.pos[1] + Math.floor(rows / 2), rows) - Math.floor(rows / 2));
        if (d <= 2 * CASTLE_RADIUS)
          warnings.push(`castles of players ${a.player.index} and ${b.player.index} are only ${d} apart; their land overlaps`);
      }
    }
    const pins = waterVertices(m);
    for (const c of plans) {
      prepareCastleSite(m, c.pos[0], c.pos[1], warnings, c.player.index);
      pins[m.pos(c.pos[0], c.pos[1])] = 1;
      for (const [nx, ny] of nbs(m, c.pos[0], c.pos[1])) pins[m.pos(nx, ny)] = 1;
    }
    limitSlopes(m, maxSlope, pins);
  }

  const dummy = (name, len) => (template.tables[name].has(0) ? template.tables[name].get(0).slice() : new Uint8Array(len));
  const serfT = new Map([[0, dummy("serf", 16)]]);
  const flagT = new Map([[0, dummy("flag", 70)]]);
  const bldT = new Map([[0, dummy("building", 18)]]);
  const invT = new Map();
  const tick = u16(header, H.TICK);
  const serfCounts = {};
  header.set(geometryHeader(size), 0);
  put16(header, H.MAP_SIZE, size);

  plans.forEach((c, k) => {
    const pi = c.player.index;
    const bi = k + 1, fi = k + 1, ii = k;
    const [x, y] = c.pos;
    const fx = mod(x + 1, cols), fy = mod(y + 1, rows);
    const saved = s.posToSaved(x, y);
    const b = new Uint8Array(18);
    put32(b, 0, saved); b[4] = (24 << 2) | pi; b[5] = 0x50; put16(b, 6, fi); b[8] = b[9] = 0xFF; put32(b, 14, ii * 120);
    bldT.set(bi, b);
    const f = new Uint8Array(70);
    f[3] = pi << 6; f[4] = 0x40; put32(f, 36 + 16, bi * 18); f[66] = 0xC0; f[68] = 0x80;
    flagT.set(fi, f);
    const p = m.pos(x, y);
    m.setObj(p, 4); m.setObjIndex(p, bi); m.setPaths(p, 1 << 1); m.a[4 * p] |= 0x40;
    const q = m.pos(fx, fy);
    m.setObj(q, 1); m.setObjIndex(q, fi); m.setPaths(q, 1 << 4); m.a[4 * q] |= 0x80;

    const idleLast = new Map();
    const counts = new Array(27).fill(0);
    let generic = 0, knights = 0;
    const addSerf = (tname, state, t, counter = 0) => {
      const si = serfT.size;
      const r = new Uint8Array(16);
      r[0] = (ST[tname] << 2) | pi; put16(r, 2, counter); put32(r, 4, saved); put16(r, 8, t & 0xFFFF); r[10] = state;
      if (state === 1) put16(r, 14, ii);
      serfT.set(si, r);
      return si;
    };
    addSerf("transporter_inventory", 12, tick);
    counts[ST.transporter] += 1;
    let kn = 0;
    for (const tname of c.serfs) {
      let si;
      if (tname.startsWith("knight")) {
        si = addSerf(tname, 1, tick, Math.max(0, 5384 - 8 * kn));
        kn++;
        knights += 1 + Number(tname[tname.length - 1]);
      } else si = addSerf(tname, 1, tick);
      idleLast.set(ST[tname], si);
      counts[ST[tname]] += 1;
      if (tname === "generic") generic++;
    }
    serfCounts[pi] = counts;
    const inv = new Uint8Array(120);
    inv[0] = pi; put16(inv, 2, fi); put16(inv, 4, bi);
    c.stock.forEach((n, j) => put16(inv, 6 + 2 * j, n));
    put16(inv, 64, generic);
    for (const [t, si] of idleLast) put16(inv, 66 + 2 * t, si);
    invT.set(ii, inv);
    c.military = knights;
    c.indices = [bi, fi, ii];
  });

  const land = {};
  for (const c of plans) land[c.player.index] = 0;
  if (plans.length) {
    for (let p = 0; p < cols * rows; p++) m.setOwner(p, null);
    const ownerDist = new Map();
    for (const c of plans) {
      const [x, y] = c.pos;
      for (let dy = -CASTLE_RADIUS; dy <= CASTLE_RADIUS; dy++) {
        for (let dx = -CASTLE_RADIUS; dx <= CASTLE_RADIUS; dx++) {
          const d = hexDist(dx, dy);
          if (d > CASTLE_RADIUS) continue;
          const p = m.pos(x + dx, y + dy);
          const best = ownerDist.get(p);
          if (best === undefined || d < best[0]) ownerDist.set(p, [d, c.player.index]);
        }
      }
    }
    for (const [p, [, pi]] of ownerDist) { m.setOwner(p, pi); land[pi]++; }
  }

  s.tables = { serf: serfT, flag: flagT, building: bldT, inventory: invT };
  s.maxIndex = { serf: serfT.size, flag: flagT.size, building: bldT.size, inventory: invT.size };

  const N = cols * rows;
  const regions = Math.floor(N / 1024);
  const z = regions * 500;
  const perPlayer = z >> 3;
  const active = players.length;
  put16(header, HD.REGIONS, regions);
  put16(header, HD.MAP_SIZE2, size);
  put16(header, HD.SERFS_LEFT, z - s.maxIndex.serf);
  put16(header, HD.FREE_SERFS, Math.max(0, z - perPlayer * active));
  let gold = 0;
  for (let p = 0; p < N; p++) {
    const o = m.obj(p);
    if (m.mineral(p) === 1 && !(o >= 1 && o <= 4)) gold += m.amount(p);
  }
  put16(header, HD.GOLD_DEPOSIT, Math.min(gold, 0xFFFF));
  put16(header, HD.SIZE_TABLE, size <= SIZE_TABLE.length ? SIZE_TABLE[size - 1] : SIZE_TABLE[SIZE_TABLE.length - 1]);
  put16(header, HD.SERFS_PER_PLAYER, perPlayer);
  put16(header, HD.GOLD_MORALE, active * 10240);
  put16(header, HD.COL_MASK, (cols - 1) * 4);
  put16(header, H.MAX_FLAG, s.maxIndex.flag);
  put16(header, H.MAX_BUILDING, s.maxIndex.building);
  put16(header, H.MAX_SERF, s.maxIndex.serf);
  put16(header, H.MAX_INVENTORY, s.maxIndex.inventory);
  put16(header, HD.MAX_BUILDING2, s.maxIndex.building);
  put16(header, HD.MAX_FLAG2, s.maxIndex.flag);
  put16(header, 98, 0);
  for (let i = 0; i < 4; i++)
    header[HD.SETUP_FACE + i] = header[HD.SETUP_INTEL + i] = header[HD.SETUP_SUPPLIES + i] = header[HD.SETUP_REPRO + i] = 0;
  for (const p of players) {
    const humanFirst = p.human && p.index === 0;
    if (p.human) {
      if (p.index === 0) { put16(header, HD.HUMAN_SUPPLIES, p.supplies); put16(header, HD.HUMAN_REPRO, p.reproduction); }
    } else {
      header[HD.SETUP_FACE + p.index] = p.face & 255;
      header[HD.SETUP_INTEL + p.index] = p.intelligence & 255;
    }
    header[HD.SETUP_SUPPLIES + p.index] = humanFirst ? 0 : p.supplies & 255;
    header[HD.SETUP_REPRO + p.index] = humanFirst ? 0 : p.reproduction & 255;
  }

  const byIndex = new Map(players.map((p) => [p.index, p]));
  const planBy = new Map(plans.map((c) => [c.player.index, c]));
  const newPlayers = [];
  for (let i = 0; i < 4; i++) {
    if (!byIndex.has(i)) { newPlayers.push(absentPlayerRecord()); continue; }
    const p = byIndex.get(i);
    const r = (u16(template.players[i], P.INDEX) !== 0xFFFF ? template.players[i] : template.players[1]).slice();
    put16(r, P.INDEX, i);
    r[P.FLAGS] = 0x40 | (p.human ? 0 : 0x80);
    r[P.BUILD] = 0x04;
    r[P.SUPPLIES] = Math.max(0, Math.min(255, p.supplies));
    r[P.NO_CASTLE] = 1;
    const reset = Math.max(0, 60 - p.reproduction) * 50;
    put16(r, P.REPRO_RESET, reset);
    put16(r, P.REPRO_COUNTER, reset);
    const c = planBy.get(i);
    if (c) {
      const [bi, fi, ii] = c.indices;
      serfCounts[i].forEach((n, t) => put16(r, P.SERF_COUNT + 2 * t, n));
      r[P.FLAGS] |= 0x01;
      if (p.human) r[P.BUILD] |= 0x02;
      else { r[P.BUILD] |= 0x08; put16(r, P.AI_PHASE, 1); put16(r, P.AI_COUNTDOWN, 24); }
      put16(r, P.CASTLE_X, c.pos[0]); put16(r, P.CASTLE_Y, c.pos[1]);
      put16(r, 384, 0); put16(r, 386, 7);
      put16(r, P.CASTLE_BUILDING, bi); put16(r, P.CASTLE_FLAG, fi); put16(r, P.CASTLE_INVENTORY, ii);
      put32(r, P.LAND, land[i]); put32(r, P.BUILDING_SCORE, CASTLE_SCORE); put32(r, P.MILITARY_SCORE, c.military);
      put16(r, P.LAST_TICK, tick);
      r[P.NO_CASTLE] = 0;
      r[P.RESERVE_PLANKS] = c.reserve[0]; r[P.RESERVE_STONE] = c.reserve[1];
      r[P.EMERGENCY] = 1;
    }
    newPlayers.push(r);
  }
  s.players = newPlayers;
  return { save: s, warnings };
}
