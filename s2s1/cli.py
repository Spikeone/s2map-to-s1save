"""Command line interface.

  python -m s2s1 convert MAP.SWD --out <serflings dir> --slot 4 --name GRUENE_INSEL
  python -m s2s1 info MAP.SWD
  python -m s2s1 preview MAP.SWD --png out.png
  python -m s2s1 gui
"""
from __future__ import annotations

import argparse
import os
import sys

from . import pipeline
from .archive import install_save, read_archive
from .preview import render_s1, render_s2
from .swd import S2Map


def _configs(args, s2):
    game = pipeline.default_game()
    if args.config:
        game = pipeline.deep_merge(game, pipeline.load_json(args.config))
    mapping = pipeline.default_mapping(s2.landscape_name)
    if args.mapping:
        mapping = pipeline.deep_merge(mapping, pipeline.load_json(args.mapping))
    if getattr(args, "placement", None):
        pl = args.placement
        game["map"]["placement"] = [int(v) for v in pl.split(",")] if "," in pl else pl
    if getattr(args, "padding", None):
        game["map"]["padding"] = args.padding
    if getattr(args, "size", None):
        game["map"]["size"] = args.size
    if getattr(args, "no_castles", False):
        game["place_castles"] = False
    return game, mapping


def cmd_info(args):
    s2 = S2Map.load(args.map)
    print(f"title      {s2.title}")
    print(f"author     {s2.author}")
    print(f"size       {s2.width} x {s2.height}")
    print(f"landscape  {s2.landscape_name}")
    print(f"players    {s2.players}")
    for i, hq in enumerate(s2.hq):
        if hq:
            print(f"HQ slot {i}  {hq}")


def cmd_convert(args):
    s2 = S2Map.load(args.map)
    game, mapping = _configs(args, s2)
    save, conv, warnings = pipeline.run(s2, game, mapping, args.template)
    for w in warnings:
        print("warning:", w)
    data = save.to_bytes()
    if args.out_file:
        with open(args.out_file, "wb") as f:
            f.write(data)
        print(f"wrote {args.out_file} ({len(data)} bytes)")
    if args.out:
        name = args.name or os.path.splitext(os.path.basename(args.map))[0]
        install_save(args.out, args.slot, name, data)
        print(f"installed as slot {args.slot} ('{name.upper()[:14]}') in {args.out}")
    if args.png:
        castles = [conv.hq[p["hq_slot"]] for p in game["players"] if p.get("enabled", True)
                   and conv.hq[p["hq_slot"]]]
        render_s1(save.map, args.png, castles=castles)
        print(f"preview {args.png}")
    print(f"S1 map size {conv.size} ({save.map.cols}x{save.map.rows}), offset {conv.offset}")


def cmd_preview(args):
    s2 = S2Map.load(args.map)
    render_s2(s2, args.png)
    print(f"wrote {args.png}")


def cmd_slots(args):
    for i, n in enumerate(read_archive(os.path.join(args.dir, "ARCHIV.DS"))):
        print(i, n or "(free)")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="s2s1", description="Settlers 2 map -> Settlers 1 savegame")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("info", help="show S2 map header")
    p.add_argument("map")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("convert", help="convert an S2 map into an S1 savegame")
    p.add_argument("map")
    p.add_argument("--config", help="game setup JSON (merged over presets/game_default.json)")
    p.add_argument("--mapping", help="mapping JSON (merged over the landscape preset)")
    p.add_argument("--template", help="template save (default templates/serflings/FRESH_2.DS)")
    p.add_argument("--out", help="Serflings/S1 folder: writes SAVE<slot>.DS and updates ARCHIV.DS")
    p.add_argument("--slot", type=int, default=9, help="save slot 0-9 (default 9)")
    p.add_argument("--name", help="savegame name (max 14 chars)")
    p.add_argument("--out-file", help="write the save to this file instead/as well")
    p.add_argument("--png", help="write a preview PNG of the S1 map")
    p.add_argument("--placement", help="center | top-left | X,Y")
    p.add_argument("--padding", choices=["water", "desert", "mountain"])
    p.add_argument("--size", type=int, help="S1 map size 3-8 (default: smallest that fits)")
    p.add_argument("--no-castles", action="store_true", help="do not pre-place castles")
    p.set_defaults(func=cmd_convert)

    p = sub.add_parser("preview", help="render the S2 map")
    p.add_argument("map")
    p.add_argument("--png", required=True)
    p.set_defaults(func=cmd_preview)

    p = sub.add_parser("slots", help="list save slots of a folder")
    p.add_argument("dir")
    p.set_defaults(func=cmd_slots)

    p = sub.add_parser("gui", help="open the graphical interface")
    p.set_defaults(func=lambda a: __import__("s2s1.gui", fromlist=["main"]).main())

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
