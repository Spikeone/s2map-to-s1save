"""Minimal PNG previews (stdlib only) for S2 input and S1 output maps."""
from __future__ import annotations

import struct
import zlib

from .s1save import S1Map
from .swd import S2Map

S1_COLORS = {
    0: (16, 40, 120), 1: (24, 56, 150), 2: (36, 76, 176), 3: (60, 104, 200),
    4: (190, 180, 110), 5: (70, 150, 50), 6: (110, 160, 60), 7: (130, 150, 60),
    8: (200, 180, 120), 9: (210, 190, 130), 10: (220, 200, 140),
    11: (130, 110, 90), 12: (120, 100, 85), 13: (110, 95, 80),
    14: (225, 225, 235), 15: (250, 250, 255),
}
S2_COLORS = {
    0x00: (160, 160, 70), 0x01: (130, 110, 90), 0x02: (250, 250, 255), 0x03: (80, 90, 60),
    0x04: (210, 190, 130), 0x05: (36, 76, 176), 0x06: (60, 104, 200), 0x07: (220, 200, 140),
    0x08: (70, 150, 50), 0x09: (80, 160, 55), 0x0A: (90, 170, 60), 0x0B: (120, 100, 85),
    0x0C: (110, 95, 80), 0x0D: (100, 90, 75), 0x0E: (150, 150, 70), 0x0F: (100, 170, 80),
    0x10: (200, 60, 20), 0x12: (110, 160, 60), 0x13: (16, 40, 120), 0x22: (140, 120, 95),
}


def _shade(c, h, hmax):
    f = 0.75 + 0.5 * (h / max(1, hmax))
    return tuple(max(0, min(255, int(v * f))) for v in c)


def write_png(path, width, height, pixels):
    """pixels: bytearray of RGB, row-major."""
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw += pixels[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


class _Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    def put(self, x, y, c):
        x %= self.w
        if 0 <= y < self.h:
            o = (y * self.w + x) * 3
            self.px[o:o + 3] = bytes(c)

    def rect(self, x, y, w, h, c):
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.put(xx, yy, c)


def _obj_color(o):
    if 8 <= o <= 31:
        return (20, 80, 20)
    if 72 <= o <= 85:
        return (150, 150, 150)
    if o in (1,):
        return (255, 255, 255)
    if 2 <= o <= 4:
        return (230, 30, 30)
    if o >= 86:
        return (90, 60, 40)
    return None


def render_s1(m: S1Map, path, scale=4, castles=()):
    """Render in S1 screen layout (each row shifted half a tile left)."""
    S = scale
    cv = _Canvas(m.cols * S, m.rows * S)
    for y in range(m.rows):
        shift = -(y * S) // 2
        for x in range(m.cols):
            p = y * m.cols + x
            h = m.height(p)
            sx = x * S + shift
            cv.rect(sx, y * S, S // 2, S, _shade(S1_COLORS[m.type_up(p)], h, 31))
            cv.rect(sx + S // 2, y * S, S - S // 2, S, _shade(S1_COLORS[m.type_down(p)], h, 31))
            c = _obj_color(m.obj(p))
            if c:
                cv.rect(sx + S // 4, y * S + S // 4, max(1, S // 2), max(1, S // 2), c)
    for (x, y) in castles:
        sx = x * S - (y * S) // 2
        cv.rect(sx - S, y * S - S, 3 * S, 3 * S, (255, 0, 0))
    write_png(path, cv.w, cv.h, cv.px)


def render_s2(s2: S2Map, path, scale=4):
    """Render in S2 layout (odd rows shifted half a node right)."""
    S = scale
    cv = _Canvas(s2.width * S + S // 2, s2.height * S)
    hmax = max(s2.blocks["height"])
    for y in range(s2.height):
        shift = (S // 2) if y & 1 else 0
        for x in range(s2.width):
            h = s2.get("height", x, y)
            sx = x * S + shift
            c1 = S2_COLORS.get(s2.terrain1(x, y), (255, 0, 255))
            c2 = S2_COLORS.get(s2.terrain2(x, y), (255, 0, 255))
            cv.rect(sx, y * S, S // 2, S, _shade(c1, h, hmax))
            cv.rect(sx + S // 2, y * S, S - S // 2, S, _shade(c2, h, hmax))
            t = s2.get("obj_type", x, y)
            c = (20, 80, 20) if t in (0xC4, 0xC5, 0xC6) else (150, 150, 150) if t in (0xCC, 0xCD) else None
            if c:
                cv.rect(sx + S // 4, y * S + S // 4, max(1, S // 2), max(1, S // 2), c)
    for pos in s2.hq:
        if pos:
            x, y = pos
            sx = x * S + ((S // 2) if y & 1 else 0)
            cv.rect(sx - S, y * S - S, 3 * S, 3 * S, (255, 0, 0))
    write_png(path, cv.w, cv.h, cv.px)
