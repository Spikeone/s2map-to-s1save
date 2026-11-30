// High level: S2 map bytes + config -> S1 savegame bytes (port of s2s1/pipeline.py).
import { convert } from "./convert.js";
import { GAME_DEFAULT, MAPPING_GREENLAND, TEMPLATE_B64 } from "./data.js";
import { buildSave, playersFromConfig } from "./game.js";
import { HEADER_SIZE, PLAYER_SIZE } from "./s1save.js";

const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

export function b64decode(s) {
  s = s.replace(/[^A-Za-z0-9+/]/g, "");
  const out = new Uint8Array(Math.floor((s.length * 3) / 4));
  let o = 0, buf = 0, bits = 0;
  for (const ch of s) {
    buf = (buf << 6) | B64.indexOf(ch);
    bits += 6;
    if (bits >= 8) { bits -= 8; out[o++] = (buf >> bits) & 255; }
  }
  return out.subarray(0, o);
}

export function loadTemplate() {
  const d = b64decode(TEMPLATE_B64);
  let o = 0;
  const take = (n) => { const r = d.slice(o, o + n); o += n; return r; };
  const header = take(HEADER_SIZE);
  const players = [0, 1, 2, 3].map(() => take(PLAYER_SIZE));
  const tables = {
    serf: new Map([[0, take(16)]]),
    flag: new Map([[0, take(70)]]),
    building: new Map([[0, take(18)]]),
    inventory: new Map(),
  };
  return { header, players, tables };
}

export const clone = (o) => JSON.parse(JSON.stringify(o));

export function deepMerge(base, over) {
  const out = clone(base);
  for (const [k, v] of Object.entries(over || {})) {
    if (v && typeof v === "object" && !Array.isArray(v) && out[k] && typeof out[k] === "object" && !Array.isArray(out[k]))
      out[k] = deepMerge(out[k], v);
    else out[k] = clone(v);
  }
  return out;
}

export const defaultGame = () => clone(GAME_DEFAULT);
export const defaultMapping = () => clone(MAPPING_GREENLAND);

/** Returns {save, conv, warnings, bytes}. */
export function run(s2, game, mapping) {
  const mcfg = game.map || {};
  const conv = convert(s2, mapping, mcfg.size ?? "auto", mcfg.placement ?? "center",
    mcfg.padding ?? "water", mcfg.padding_height ?? null);
  const players = playersFromConfig(game);
  const { save, warnings } = buildSave(loadTemplate(), conv, players,
    game.place_castles ?? true, game.consume_tools ?? true);
  return { save, conv, warnings, bytes: save.toBytes() };
}

/** ARCHIV.DS with one used slot (others free). */
export function archiveBytes(slot, name, existing = null) {
  const out = new Uint8Array(160);
  const free = "     FREI     ";
  for (let i = 0; i < 10; i++) {
    let used = false, n = free;
    if (existing && existing.length >= 160 && existing[i * 16 + 15] === 1) {
      used = true;
      n = String.fromCharCode(...existing.subarray(i * 16, i * 16 + 14));
    }
    if (i === slot) { used = true; n = name.toUpperCase().slice(0, 14).padEnd(14, " "); }
    for (let k = 0; k < 14; k++) {
      const c = n.charCodeAt(k);
      out[i * 16 + k] = c < 128 ? c : 0x3F;
    }
    out[i * 16 + 14] = 0xFF;
    out[i * 16 + 15] = used ? 1 : 0;
  }
  return out;
}
