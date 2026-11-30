// Settlers 2 map reader (.SWD/.WLD), port of s2s1/swd.py.

export const BLOCK_NAMES = ["height", "terrain1", "terrain2", "roads", "obj_index", "obj_type",
  "animals", "unknown7", "build", "unknown9", "unknown10", "resources", "shading", "lakes"];
export const LANDSCAPES = { 0: "greenland", 1: "wasteland", 2: "winterworld" };

const CP437_HIGH = "ÇüéâäàåçêëèïîìÄÅÉæÆôöòûùÿÖÜ¢£¥₧ƒáíóúñÑªº¿⌐¬½¼¡«»░▒▓│┤╡╢╖╕╣║╗╝╜╛┐└┴┬├─┼╞╟╚╔╩╦╠═╬╧╨╤╥╙╘╒╓╫╪┘┌█▄▌▐▀αßΓπΣσµτΦΘΩδ∞φε∩≡±≥≤⌠⌡÷≈°∙·√ⁿ²■ ";

function cstr(bytes) {
  let s = "";
  for (const b of bytes) {
    if (b === 0) break;
    s += b < 128 ? String.fromCharCode(b) : CP437_HIGH[b - 128];
  }
  return s.trim();
}

const rd16 = (d, o) => d[o] | (d[o + 1] << 8);
const rd32 = (d, o) => (d[o] | (d[o + 1] << 8) | (d[o + 2] << 16)) + d[o + 3] * 0x1000000;

export class S2Map {
  constructor(props) { Object.assign(this, props); }

  idx(x, y) {
    const w = this.width, h = this.height;
    return (((y % h) + h) % h) * w + (((x % w) + w) % w);
  }
  get(name, x, y) { return this.blocks[name][this.idx(x, y)]; }
  terrain1(x, y) { return this.blocks.terrain1[this.idx(x, y)] & 0x3F; }
  terrain2(x, y) { return this.blocks.terrain2[this.idx(x, y)] & 0x3F; }
  get landscapeName() { return LANDSCAPES[this.landscape] || `landscape${this.landscape}`; }

  static parse(data) {
    const sig = String.fromCharCode(...data.subarray(0, 10));
    if (sig !== "WORLD_V1.0") throw new Error("not a Settlers 2 map (missing WORLD_V1.0 signature)");
    const title = cstr(data.subarray(10, 30));
    let width = rd16(data, 0x1E), height = rd16(data, 0x20);
    const landscape = data[0x22], players = data[0x23];
    const author = cstr(data.subarray(0x24, 0x38));
    const hq = [];
    for (let i = 0; i < 7; i++) {
      const x = rd16(data, 0x38 + 2 * i), y = rd16(data, 0x46 + 2 * i);
      hq.push(x === 0xFFFF || y === 0xFFFF ? null : [x, y]);
    }
    let o = 0x926;
    let s = rd16(data, o);
    if (s === 0) { o += 2; s = rd16(data, o); }
    if (s !== 0x2711) throw new Error(`unexpected map data signature 0x${s.toString(16)} at 0x${o.toString(16)}`);
    const bw = rd16(data, o + 6), bh = rd16(data, o + 8);
    if (bw !== width || bh !== height) { width = bw; height = bh; }
    o += 10;
    const blocks = {};
    for (const name of BLOCK_NAMES) {
      if (rd16(data, o) !== 0x2710) throw new Error(`bad block marker for ${name} at 0x${o.toString(16)}`);
      const mult = rd16(data, o + 10), ln = rd32(data, o + 12);
      o += 16;
      if (mult === 0) { blocks[name] = new Uint8Array(width * height); continue; }
      if (ln !== width * height) throw new Error(`block ${name}: length ${ln} != ${width}x${height}`);
      if (o + ln > data.length) throw new Error(`block ${name} truncated`);
      blocks[name] = data.slice(o, o + ln);
      o += ln;
    }
    const typ = blocks.obj_type, idx = blocks.obj_index;
    for (let i = 0; i < typ.length; i++) {
      if (typ[i] === 0x80 && idx[i] < 7) hq[idx[i]] = [i % width, Math.floor(i / width)];
    }
    return new S2Map({ title, author, width, height, landscape, players, hq, blocks });
  }
}
