"""Reader/writer for original Settlers 1 savegames (SAVEn.DS).

Layout (little endian), see docs/S1_FORMAT.md:
  0      250 B   game header
  250    4 x 8628 B player records
  34762  8 x cols x rows map (per row: 4*cols bytes pass A, 4*cols bytes pass B)
  ...    serf, flag, building, inventory tables; each = presence bitmap
         (4 * ceil(max/32) bytes, MSB first) followed by the records of the
         set entries (16 / 70 / 18 / 120 bytes).

The writer is lossless: every byte that is read is kept, so
``S1Save.parse(data).to_bytes() == data`` for valid saves.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

HEADER_SIZE = 250
PLAYER_SIZE = 8628
PLAYER_COUNT = 4
MAP_OFFSET = HEADER_SIZE + PLAYER_COUNT * PLAYER_SIZE  # 34762

# header offsets (u16)
H_GAME_TYPE = 74
H_TICK = 78
H_RNG = 84
H_MAX_FLAG = 90
H_MAX_BUILDING = 92
H_MAX_SERF = 94
H_NEXT_INDEX = 96
H_MAX_INVENTORY = 174
H_MAX_NEXT_INDEX = 180
H_MAP_SIZE = 190
H_GOLD_MORALE = 200

TABLES = (  # name, header offset of the max index, record size
    ("serf", H_MAX_SERF, 16),
    ("flag", H_MAX_FLAG, 70),
    ("building", H_MAX_BUILDING, 18),
    ("inventory", H_MAX_INVENTORY, 120),
)
RECORD_SIZE = {name: size for name, _, size in TABLES}

# tile objects that store an object index in pass B instead of minerals
OBJ_FLAG, OBJ_SMALL_BUILDING, OBJ_LARGE_BUILDING, OBJ_CASTLE = 1, 2, 3, 4


def map_dims(size: int) -> tuple[int, int]:
    """Map size number -> (cols, rows)."""
    return 1 << (5 + size // 2), 1 << (5 + (size - 1) // 2)


def size_for_dims(cols: int, rows: int) -> int:
    for size in range(1, 21):
        if map_dims(size) == (cols, rows):
            return size
    raise ValueError(f"no S1 map size for {cols}x{rows}")


def geometry_header(size: int) -> bytes:
    """Header bytes 0..67: map geometry constants of the original engine.

    Positions are byte offsets into the in-memory map where a row holds
    8*cols bytes and a tile 4 bytes. Verified against saves of sizes 3 and 6.
    """
    cols, rows = map_dims(size)
    cs = cols.bit_length() - 1
    row = 8 * cols
    col_mask = (cols - 1) * 4
    row_mask = (rows - 1) * row
    pos_mask = row_mask + col_mask
    return struct.pack(
        "<IIIIHIIIIIIHHHIHIHHHHH",
        pos_mask, 4, row + 4, row, col_mask, pos_mask, row_mask, row_mask + 4,
        row + col_mask, row, cols * rows, cs + 1, cols - 1, rows - 1, 4 * cols,
        col_mask, row_mask, cols // 2, rows // 2, cols, rows, 10)


def bitmap_len(count: int) -> int:
    return 4 * ((count + 31) // 32)


def u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def put16(b: bytearray, o: int, v: int):
    struct.pack_into("<H", b, o, v & 0xFFFF)


def put32(b: bytearray, o: int, v: int):
    struct.pack_into("<I", b, o, v & 0xFFFFFFFF)


@dataclass
class S1Map:
    """Map tiles. Raw bytes are kept per tile (pass A: a0..a3, pass B: b0..b3)."""
    cols: int
    rows: int
    a: bytearray = field(default=None)  # 4 bytes per tile, index = 4*pos
    b: bytearray = field(default=None)

    def __post_init__(self):
        n = self.cols * self.rows
        if self.a is None:
            self.a = bytearray(4 * n)
        if self.b is None:
            self.b = bytearray(4 * n)

    @property
    def col_size(self):
        return self.cols.bit_length() - 1

    def pos(self, x, y):
        return ((y % self.rows) * self.cols) + (x % self.cols)

    # --- pass A
    def paths(self, p): return self.a[4 * p] & 0x3F
    def set_paths(self, p, v): self.a[4 * p] = (self.a[4 * p] & 0xC0) | (v & 0x3F)
    def height(self, p): return self.a[4 * p + 1] & 0x1F
    def set_height(self, p, h): self.a[4 * p + 1] = (self.a[4 * p + 1] & 0xE0) | (h & 0x1F)

    def owner(self, p):
        """Owner player index or None."""
        v = self.a[4 * p + 1]
        return (v >> 5) & 3 if v & 0x80 else None

    def set_owner(self, p, player):
        v = self.a[4 * p + 1] & 0x1F
        if player is not None:
            v |= 0x80 | ((player & 3) << 5)
        self.a[4 * p + 1] = v

    def type_up(self, p): return self.a[4 * p + 2] >> 4
    def type_down(self, p): return self.a[4 * p + 2] & 0x0F
    def set_types(self, p, up, down): self.a[4 * p + 2] = ((up & 15) << 4) | (down & 15)
    def obj(self, p): return self.a[4 * p + 3] & 0x7F
    def set_obj(self, p, o): self.a[4 * p + 3] = (self.a[4 * p + 3] & 0x80) | (o & 0x7F)

    # --- pass B
    def obj_index(self, p): return u16(self.b, 4 * p)
    def set_obj_index(self, p, i): put16(self.b, 4 * p, i)
    def mineral(self, p): return self.b[4 * p] >> 5
    def amount(self, p): return self.b[4 * p] & 0x1F

    def set_resource(self, p, mineral, amount):
        self.b[4 * p] = ((mineral & 7) << 5) | (amount & 0x1F)
        self.b[4 * p + 1] = 0

    def serf(self, p): return u16(self.b, 4 * p + 2)
    def set_serf(self, p, s): put16(self.b, 4 * p + 2, s)

    # --- (de)serialisation
    @classmethod
    def parse(cls, data, offset, cols, rows):
        m = cls(cols, rows)
        row = 4 * cols
        o = offset
        for y in range(rows):
            m.a[y * row:(y + 1) * row] = data[o:o + row]
            m.b[y * row:(y + 1) * row] = data[o + row:o + 2 * row]
            o += 2 * row
        return m

    def to_bytes(self):
        row = 4 * self.cols
        out = bytearray()
        for y in range(self.rows):
            out += self.a[y * row:(y + 1) * row]
            out += self.b[y * row:(y + 1) * row]
        return bytes(out)


@dataclass
class S1Save:
    header: bytearray
    players: list            # 4 x bytearray(8628)
    map: S1Map
    tables: dict             # name -> {index: bytearray(record)}
    max_index: dict          # name -> slot count used for the bitmap

    # ---- header helpers
    def h16(self, off): return u16(self.header, off)
    def set_h16(self, off, v): put16(self.header, off, v)

    @property
    def map_size(self): return self.h16(H_MAP_SIZE)

    @classmethod
    def parse(cls, data: bytes) -> "S1Save":
        header = bytearray(data[:HEADER_SIZE])
        players = [bytearray(data[HEADER_SIZE + i * PLAYER_SIZE:HEADER_SIZE + (i + 1) * PLAYER_SIZE])
                   for i in range(PLAYER_COUNT)]
        size = u16(header, H_MAP_SIZE)
        cols, rows = map_dims(size)
        m = S1Map.parse(data, MAP_OFFSET, cols, rows)
        o = MAP_OFFSET + 8 * cols * rows
        tables, maxes = {}, {}
        for name, hoff, rec in TABLES:
            n = u16(header, hoff)
            maxes[name] = n
            bm = data[o:o + bitmap_len(n)]
            o += len(bm)
            recs = {}
            for i in range(n):
                if bm[i >> 3] & (0x80 >> (i & 7)):
                    recs[i] = bytearray(data[o:o + rec])
                    o += rec
            tables[name] = recs
        if o != len(data):
            raise ValueError(f"trailing data: parsed {o} of {len(data)} bytes")
        return cls(header, players, m, tables, maxes)

    @classmethod
    def load(cls, path) -> "S1Save":
        with open(path, "rb") as f:
            return cls.parse(f.read())

    def to_bytes(self) -> bytes:
        out = bytearray(self.header)
        for name, hoff, _ in TABLES:  # keep header max indices consistent
            put16(out, hoff, self.max_index[name])
        for p in self.players:
            assert len(p) == PLAYER_SIZE
            out += p
        out += self.map.to_bytes()
        for name, _, rec in TABLES:
            n = self.max_index[name]
            bm = bytearray(bitmap_len(n))
            body = bytearray()
            for i in sorted(self.tables[name]):
                if i >= n:
                    raise ValueError(f"{name} index {i} >= max {n}")
                r = self.tables[name][i]
                assert len(r) == rec, (name, i, len(r))
                bm[i >> 3] |= 0x80 >> (i & 7)
                body += r
            out += bm + body
        return bytes(out)

    def save(self, path):
        with open(path, "wb") as f:
            f.write(self.to_bytes())

    # ---- position encoding used in serf/building records
    def pos_to_saved(self, x, y):
        """Inverse of Freeserf's pos_from_saved_value (see docs)."""
        cs = self.map.col_size
        return ((y << (cs + 1)) | x) << 2

    def pos_from_saved(self, v):
        cs = self.map.col_size
        v >>= 2
        x = v & (self.map.cols - 1)
        v >>= cs + 1
        y = v & (self.map.rows - 1)
        return x, y
