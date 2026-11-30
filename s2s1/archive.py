"""ARCHIV.DS: 10 save slots x 16 bytes (14 name chars, 0xFF, used flag)."""
from __future__ import annotations

import os

SLOTS = 10
FREE_NAME = "     FREI     "


def read_archive(path) -> list:
    """Return 10 entries: name (str) or None for free slots."""
    if not os.path.exists(path):
        return [None] * SLOTS
    data = open(path, "rb").read()
    out = []
    for i in range(SLOTS):
        e = data[i * 16:(i + 1) * 16]
        if len(e) < 16 or e[15] != 1:
            out.append(None)
        else:
            out.append(e[:14].decode("cp437").rstrip())
    return out


def _entry(name):
    if name is None:
        raw = FREE_NAME.encode("cp437")
        return raw + b"\xff\x00"
    n = name.upper()[:14].ljust(14).encode("cp437", errors="replace")
    return n + b"\xff\x01"


def write_archive(path, entries: list):
    data = b"".join(_entry(entries[i] if i < len(entries) else None) for i in range(SLOTS))
    with open(path, "wb") as f:
        f.write(data)


def install_save(folder, slot: int, name: str, save_bytes: bytes):
    """Write SAVE<slot>.DS and register the name in ARCHIV.DS (keeps other slots)."""
    if not 0 <= slot < SLOTS:
        raise ValueError("slot must be 0..9")
    apath = os.path.join(folder, "ARCHIV.DS")
    entries = read_archive(apath)
    entries[slot] = name
    with open(os.path.join(folder, f"SAVE{slot}.DS"), "wb") as f:
        f.write(save_bytes)
    write_archive(apath, entries)
