"""High level: S2 map file + config -> S1 savegame bytes."""
from __future__ import annotations

import copy
import json
import os

from .convert import convert
from .game import build_save, players_from_config
from .s1save import S1Save
from .swd import S2Map

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRESETS = os.path.join(ROOT, "presets")
DEFAULT_TEMPLATE = os.path.join(ROOT, "templates", "serflings", "FRESH_2.DS")


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def default_mapping(landscape: str = "greenland") -> dict:
    p = os.path.join(PRESETS, f"mapping_{landscape}.json")
    if not os.path.exists(p):
        p = os.path.join(PRESETS, "mapping_greenland.json")
    return load_json(p)


def default_game() -> dict:
    return load_json(os.path.join(PRESETS, "game_default.json"))


def run(s2: S2Map, game_cfg: dict, mapping: dict, template_path=None):
    """Returns (S1Save, ConvertResult, warnings)."""
    mcfg = game_cfg.get("map", {})
    conv = convert(s2, mapping, size=mcfg.get("size", "auto"), placement=mcfg.get("placement", "center"),
                   padding=mcfg.get("padding", "water"), padding_height=mcfg.get("padding_height"))
    template = S1Save.load(template_path or DEFAULT_TEMPLATE)
    players = players_from_config(game_cfg)
    save, warnings = build_save(template, conv, players,
                                place_castles=game_cfg.get("place_castles", True),
                                consume_tools=game_cfg.get("consume_tools", True))
    return save, conv, warnings
