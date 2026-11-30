"""Reader for Settlers 2 map files (.WLD / .SWD, signature WORLD_V1.0).

Header (little endian):
  0x00  10  "WORLD_V1.0"
  0x0A  20  title (cp437, NUL padded)
  0x1E  u16 width, 0x20 u16 height
  0x22  u8  landscape (0 greenland, 1 wasteland, 2 winter world)
  0x23  u8  number of players
  0x24  20  author
  0x38  7 x u16 HQ x,  0x46  7 x u16 HQ y   (0xFFFF = unused)
  0x54  u8 invalid flag, 0x55 7 x u8 player faces
  0x5C  250 x 9 area infos
  0x926 u16 0x2711, u32 0, u16 w, u16 h      (optionally an extra 0 word)
Then 14 blocks, each: u16 0x2710, u32 0, u16 w, u16 h, u16 mult, u32 len, data[len].
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

BLOCK_NAMES = (
    "height", "terrain1", "terrain2", "roads", "obj_index", "obj_type",
    "animals", "unknown7", "build", "unknown9", "unknown10", "resources",
    "shading", "lakes",
)

LANDSCAPES = {0: "greenland", 1: "wasteland", 2: "winterworld"}


def _cstr(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("cp437", errors="replace").strip()


@dataclass
class S2Map:
    title: str
    author: str
    width: int
    height: int
    landscape: int
    players: int
    hq: list                      # [(x, y) or None] * 7
    blocks: dict = field(default_factory=dict)   # name -> bytes (w*h)

    def idx(self, x, y):
        return (y % self.height) * self.width + (x % self.width)

    def get(self, name, x, y):
        return self.blocks[name][self.idx(x, y)]

    def terrain1(self, x, y):
        """Triangle below the node {P, SW, SE} (low 6 bits; 0x40 = harbour flag)."""
        return self.blocks["terrain1"][self.idx(x, y)] & 0x3F

    def terrain2(self, x, y):
        """Triangle right-below the node {P, E, SE}."""
        return self.blocks["terrain2"][self.idx(x, y)] & 0x3F

    @property
    def landscape_name(self):
        return LANDSCAPES.get(self.landscape, f"landscape{self.landscape}")

    @classmethod
    def parse(cls, data: bytes) -> "S2Map":
        if data[:10] != b"WORLD_V1.0":
            raise ValueError("not a Settlers 2 map (missing WORLD_V1.0 signature)")
        title = _cstr(data[10:30])
        w, h = struct.unpack_from("<HH", data, 0x1E)
        landscape, players = data[0x22], data[0x23]
        author = _cstr(data[0x24:0x38])
        xs = struct.unpack_from("<7H", data, 0x38)
        ys = struct.unpack_from("<7H", data, 0x46)
        hq = [None if x == 0xFFFF or y == 0xFFFF else (x, y) for x, y in zip(xs, ys)]
        o = 0x926
        sig = struct.unpack_from("<H", data, o)[0]
        if sig == 0:          # "extra word" bug of some original maps
            o += 2
            sig = struct.unpack_from("<H", data, o)[0]
        if sig != 0x2711:
            raise ValueError(f"unexpected map data signature 0x{sig:04x} at 0x{o:x}")
        _, bw, bh = struct.unpack_from("<IHH", data, o + 2)
        if (bw, bh) != (w, h):
            w, h = bw, bh   # long-title variant: trust the data header
        o += 10
        blocks = {}
        for name in BLOCK_NAMES:
            marker, _, bw, bh, mult, ln = struct.unpack_from("<HIHHHI", data, o)
            if marker != 0x2710:
                raise ValueError(f"bad block marker for {name} at 0x{o:x}")
            o += 16
            if mult == 0:
                blocks[name] = bytes(w * h)
                continue
            if ln != w * h:
                raise ValueError(f"block {name}: length {ln} != {w}x{h}")
            blocks[name] = data[o:o + ln]
            o += ln
        # HQ objects in the object layer override the header (header may be stale)
        typ, idx = blocks["obj_type"], blocks["obj_index"]
        for i, t in enumerate(typ):
            if t == 0x80 and idx[i] < 7:
                hq[idx[i]] = (i % w, i // w)
        return cls(title, author, w, h, landscape, players, hq, blocks)

    @classmethod
    def load(cls, path) -> "S2Map":
        with open(path, "rb") as f:
            return cls.parse(f.read())
