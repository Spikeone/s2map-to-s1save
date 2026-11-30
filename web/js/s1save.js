// Settlers 1 savegame model (port of s2s1/s1save.py). See docs/S1_FORMAT.md.

export const HEADER_SIZE = 250;
export const PLAYER_SIZE = 8628;
export const MAP_OFFSET = HEADER_SIZE + 4 * PLAYER_SIZE; // 34762

export const H = {
  TICK: 78, MAX_FLAG: 90, MAX_BUILDING: 92, MAX_SERF: 94, MAX_INVENTORY: 174, MAP_SIZE: 190,
};
export const TABLES = [
  ["serf", H.MAX_SERF, 16],
  ["flag", H.MAX_FLAG, 70],
  ["building", H.MAX_BUILDING, 18],
  ["inventory", H.MAX_INVENTORY, 120],
];

export const mod = (a, n) => ((a % n) + n) % n;

export function mapDims(size) {
  return [1 << (5 + Math.floor(size / 2)), 1 << (5 + Math.floor((size - 1) / 2))];
}

export function u16(b, o) { return b[o] | (b[o + 1] << 8); }
export function u32(b, o) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16)) + b[o + 3] * 0x1000000; }
export function put16(b, o, v) { v &= 0xFFFF; b[o] = v & 255; b[o + 1] = v >> 8; }
export function put32(b, o, v) {
  v = v >>> 0;
  b[o] = v & 255; b[o + 1] = (v >>> 8) & 255; b[o + 2] = (v >>> 16) & 255; b[o + 3] = (v >>> 24) & 255;
}

export function bitmapLen(n) { return 4 * Math.floor((n + 31) / 32); }

/** Header bytes 0..67: geometry constants of the original engine. */
export function geometryHeader(size) {
  const [cols, rows] = mapDims(size);
  const cs = Math.log2(cols);
  const row = 8 * cols;
  const colMask = (cols - 1) * 4;
  const rowMask = (rows - 1) * row;
  const posMask = rowMask + colMask;
  const out = new Uint8Array(68);
  let o = 0;
  const w32 = (v) => { put32(out, o, v); o += 4; };
  const w16 = (v) => { put16(out, o, v); o += 2; };
  w32(posMask); w32(4); w32(row + 4); w32(row); w16(colMask); w32(posMask); w32(rowMask);
  w32(rowMask + 4); w32(row + colMask); w32(row); w32(cols * rows); w16(cs + 1); w16(cols - 1);
  w16(rows - 1); w32(4 * cols); w16(colMask); w32(rowMask); w16(cols / 2); w16(rows / 2);
  w16(cols); w16(rows); w16(10);
  return out;
}

export class S1Map {
  constructor(cols, rows) {
    this.cols = cols;
    this.rows = rows;
    this.a = new Uint8Array(4 * cols * rows);
    this.b = new Uint8Array(4 * cols * rows);
  }
  get colSize() { return Math.log2(this.cols); }
  pos(x, y) { return mod(y, this.rows) * this.cols + mod(x, this.cols); }
  paths(p) { return this.a[4 * p] & 0x3F; }
  setPaths(p, v) { this.a[4 * p] = (this.a[4 * p] & 0xC0) | (v & 0x3F); }
  height(p) { return this.a[4 * p + 1] & 0x1F; }
  setHeight(p, h) { this.a[4 * p + 1] = (this.a[4 * p + 1] & 0xE0) | (h & 0x1F); }
  owner(p) { const v = this.a[4 * p + 1]; return v & 0x80 ? (v >> 5) & 3 : null; }
  setOwner(p, pl) {
    let v = this.a[4 * p + 1] & 0x1F;
    if (pl !== null && pl !== undefined) v |= 0x80 | ((pl & 3) << 5);
    this.a[4 * p + 1] = v;
  }
  typeUp(p) { return this.a[4 * p + 2] >> 4; }
  typeDown(p) { return this.a[4 * p + 2] & 15; }
  setTypes(p, up, down) { this.a[4 * p + 2] = ((up & 15) << 4) | (down & 15); }
  obj(p) { return this.a[4 * p + 3] & 0x7F; }
  setObj(p, o) { this.a[4 * p + 3] = (this.a[4 * p + 3] & 0x80) | (o & 0x7F); }
  objIndex(p) { return u16(this.b, 4 * p); }
  setObjIndex(p, i) { put16(this.b, 4 * p, i); }
  mineral(p) { return this.b[4 * p] >> 5; }
  amount(p) { return this.b[4 * p] & 0x1F; }
  setResource(p, mineral, amount) { this.b[4 * p] = ((mineral & 7) << 5) | (amount & 0x1F); this.b[4 * p + 1] = 0; }
  serf(p) { return u16(this.b, 4 * p + 2); }

  static parse(data, offset, cols, rows) {
    const m = new S1Map(cols, rows);
    const row = 4 * cols;
    let o = offset;
    for (let y = 0; y < rows; y++) {
      m.a.set(data.subarray(o, o + row), y * row);
      m.b.set(data.subarray(o + row, o + 2 * row), y * row);
      o += 2 * row;
    }
    return m;
  }
  toBytes() {
    const row = 4 * this.cols;
    const out = new Uint8Array(8 * this.cols * this.rows);
    let o = 0;
    for (let y = 0; y < this.rows; y++) {
      out.set(this.a.subarray(y * row, (y + 1) * row), o);
      out.set(this.b.subarray(y * row, (y + 1) * row), o + row);
      o += 2 * row;
    }
    return out;
  }
}

export class S1Save {
  constructor(header, players, map, tables, maxIndex) {
    this.header = header;        // Uint8Array(250)
    this.players = players;      // 4 x Uint8Array(8628)
    this.map = map;              // S1Map
    this.tables = tables;        // {name: Map(index -> Uint8Array)}
    this.maxIndex = maxIndex;    // {name: count}
  }
  get mapSize() { return u16(this.header, H.MAP_SIZE); }

  static parse(data) {
    const header = data.slice(0, HEADER_SIZE);
    const players = [0, 1, 2, 3].map((i) => data.slice(HEADER_SIZE + i * PLAYER_SIZE, HEADER_SIZE + (i + 1) * PLAYER_SIZE));
    const [cols, rows] = mapDims(u16(header, H.MAP_SIZE));
    const map = S1Map.parse(data, MAP_OFFSET, cols, rows);
    let o = MAP_OFFSET + 8 * cols * rows;
    const tables = {}, maxIndex = {};
    for (const [name, hoff, rec] of TABLES) {
      const n = u16(header, hoff);
      maxIndex[name] = n;
      const bm = data.subarray(o, o + bitmapLen(n));
      o += bm.length;
      const recs = new Map();
      for (let i = 0; i < n; i++) {
        if (bm[i >> 3] & (0x80 >> (i & 7))) { recs.set(i, data.slice(o, o + rec)); o += rec; }
      }
      tables[name] = recs;
    }
    if (o !== data.length) throw new Error(`trailing data: parsed ${o} of ${data.length} bytes`);
    return new S1Save(header, players, map, tables, maxIndex);
  }

  toBytes() {
    const header = this.header.slice();
    for (const [name, hoff] of TABLES) put16(header, hoff, this.maxIndex[name]);
    const parts = [header, ...this.players, this.map.toBytes()];
    for (const [name, , rec] of TABLES) {
      const n = this.maxIndex[name];
      const bm = new Uint8Array(bitmapLen(n));
      const keys = [...this.tables[name].keys()].sort((a, b) => a - b);
      const body = new Uint8Array(keys.length * rec);
      keys.forEach((i, k) => {
        if (i >= n) throw new Error(`${name} index ${i} >= max ${n}`);
        bm[i >> 3] |= 0x80 >> (i & 7);
        body.set(this.tables[name].get(i), k * rec);
      });
      parts.push(bm, body);
    }
    const total = parts.reduce((s, p) => s + p.length, 0);
    const out = new Uint8Array(total);
    let o = 0;
    for (const p of parts) { out.set(p, o); o += p.length; }
    return out;
  }

  posToSaved(x, y) {
    const cs = this.map.colSize;
    return ((y * 2 ** (cs + 1)) + x) * 4;
  }
}
