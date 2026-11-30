// Canvas previews of the S2 input and the S1 result.

const S1_COLORS = [
  [16, 40, 120], [24, 56, 150], [36, 76, 176], [60, 104, 200],
  [190, 180, 110], [70, 150, 50], [110, 160, 60], [130, 150, 60],
  [200, 180, 120], [210, 190, 130], [220, 200, 140],
  [130, 110, 90], [120, 100, 85], [110, 95, 80],
  [225, 225, 235], [250, 250, 255],
];
const S2_COLORS = {
  0x00: [160, 160, 70], 0x01: [130, 110, 90], 0x02: [250, 250, 255], 0x03: [80, 90, 60],
  0x04: [210, 190, 130], 0x05: [36, 76, 176], 0x06: [60, 104, 200], 0x07: [220, 200, 140],
  0x08: [70, 150, 50], 0x09: [80, 160, 55], 0x0A: [90, 170, 60], 0x0B: [120, 100, 85],
  0x0C: [110, 95, 80], 0x0D: [100, 90, 75], 0x0E: [150, 150, 70], 0x0F: [100, 170, 80],
  0x10: [200, 60, 20], 0x12: [110, 160, 60], 0x13: [16, 40, 120], 0x14: [200, 60, 20],
  0x15: [200, 60, 20], 0x16: [200, 60, 20], 0x22: [140, 120, 95],
};
export const PLAYER_COLORS = [[0, 227, 227], [207, 99, 99], [223, 127, 239], [239, 239, 143]];

const shade = (c, h, hmax) => {
  const f = 0.75 + 0.5 * (h / Math.max(1, hmax));
  return [Math.min(255, c[0] * f), Math.min(255, c[1] * f), Math.min(255, c[2] * f)];
};

function canvasFor(canvas, w, h) {
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(w, h);
  const put = (x, y, c) => {
    x = ((x % w) + w) % w;
    if (y < 0 || y >= h) return;
    const o = (y * w + x) * 4;
    img.data[o] = c[0]; img.data[o + 1] = c[1]; img.data[o + 2] = c[2]; img.data[o + 3] = 255;
  };
  const rect = (x, y, rw, rh, c) => { for (let yy = y; yy < y + rh; yy++) for (let xx = x; xx < x + rw; xx++) put(xx, yy, c); };
  return { ctx, img, rect };
}

function objColor(o) {
  if (o >= 8 && o <= 31) return [20, 80, 20];
  if (o >= 72 && o <= 85) return [150, 150, 150];
  if (o === 1) return [255, 255, 255];
  if (o >= 2 && o <= 4) return [230, 30, 30];
  if (o >= 86) return [90, 60, 40];
  return null;
}

/** S1 screen layout: each row shifted half a tile left; owned land tinted. */
export function renderS1(canvas, m, scale = 4) {
  const S = scale;
  const { ctx, img, rect } = canvasFor(canvas, m.cols * S, m.rows * S);
  for (let y = 0; y < m.rows; y++) {
    const shift = -Math.floor((y * S) / 2);
    for (let x = 0; x < m.cols; x++) {
      const p = y * m.cols + x;
      const h = m.height(p);
      const sx = x * S + shift;
      let cu = shade(S1_COLORS[m.typeUp(p)], h, 31), cd = shade(S1_COLORS[m.typeDown(p)], h, 31);
      const ow = m.owner(p);
      if (ow !== null) {
        const pc = PLAYER_COLORS[ow];
        cu = cu.map((v, i) => v * 0.7 + pc[i] * 0.3);
        cd = cd.map((v, i) => v * 0.7 + pc[i] * 0.3);
      }
      rect(sx, y * S, S / 2, S, cu);
      rect(sx + S / 2, y * S, S - S / 2, S, cd);
      const c = objColor(m.obj(p));
      if (c) rect(sx + Math.floor(S / 4), y * S + Math.floor(S / 4), Math.max(1, S / 2), Math.max(1, S / 2), c);
    }
  }
  ctx.putImageData(img, 0, 0);
  // castles
  for (let p = 0; p < m.cols * m.rows; p++) {
    if (m.obj(p) !== 4) continue;
    const x = p % m.cols, y = Math.floor(p / m.cols);
    const pc = PLAYER_COLORS[m.owner(p) ?? 0];
    const sx = ((x * S - Math.floor((y * S) / 2)) % canvas.width + canvas.width) % canvas.width;
    ctx.fillStyle = `rgb(${pc.join(",")})`;
    ctx.strokeStyle = "#000";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(sx + S / 2, y * S + S / 2, 2.2 * S, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }
}

/** S2 layout: odd rows shifted half a node right; HQs as numbered circles. */
export function renderS2(canvas, s2, scale = 4) {
  const S = scale;
  const { ctx, img, rect } = canvasFor(canvas, s2.width * S + S / 2, s2.height * S);
  let hmax = 0;
  for (const v of s2.blocks.height) hmax = Math.max(hmax, v);
  for (let y = 0; y < s2.height; y++) {
    const shift = y & 1 ? S / 2 : 0;
    for (let x = 0; x < s2.width; x++) {
      const h = s2.get("height", x, y);
      const sx = x * S + shift;
      rect(sx, y * S, S / 2, S, shade(S2_COLORS[s2.terrain1(x, y)] || [255, 0, 255], h, hmax));
      rect(sx + S / 2, y * S, S - S / 2, S, shade(S2_COLORS[s2.terrain2(x, y)] || [255, 0, 255], h, hmax));
      const t = s2.get("obj_type", x, y);
      const c = t >= 0xC4 && t <= 0xC6 ? [20, 80, 20] : t === 0xCC || t === 0xCD ? [150, 150, 150] : null;
      if (c) rect(sx + S / 4, y * S + S / 4, Math.max(1, S / 2), Math.max(1, S / 2), c);
    }
  }
  ctx.putImageData(img, 0, 0);
  ctx.font = `bold ${Math.max(9, 2.6 * S)}px sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  s2.hq.forEach((pos, i) => {
    if (!pos) return;
    const [x, y] = pos;
    const sx = x * S + (y & 1 ? S / 2 : 0) + S / 2, sy = y * S + S / 2;
    ctx.fillStyle = "#fff";
    ctx.strokeStyle = "#000";
    ctx.beginPath();
    ctx.arc(sx, sy, 2.4 * S, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#000";
    ctx.fillText(String(i), sx, sy + 0.5);
  });
}
