"""Small tkinter interface for the converter (stdlib only).

python -m s2s1 gui
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import tkinter as tk
from collections import Counter
from tkinter import filedialog, messagebox, ttk

from . import pipeline
from .archive import install_save, read_archive
from .game import DEFAULT_SERFS, RESOURCES, SERF_TYPES, PlayerSetup, plan_castle
from .preview import render_s1, render_s2
from .swd import S2Map

FACES = ["0 human / none", "1 Lady Amalie", "2 Kumpy Onefinger", "3 Balduin", "4 Frollin", "5 Kallina",
         "6 Rasparuk", "7 Count Aldaba", "8 King Rolph VII", "9 Homen Doublehorn", "10 Sollok",
         "11 Player A", "12 Player B"]
S1_TERRAINS = ["water", "0 water deep", "1 water", "2 water", "3 water coast", "4 grass beach", "5 grass",
               "6 grass high", "7 grass dry", "8 desert", "9 desert", "10 desert", "11 mountain",
               "12 mountain", "13 mountain", "14 snow", "15 snow"]
S1_KINDS = ["none", "tree", "pine", "palm", "stone", "sandstone", "cross", "stub", "rock", "ruin",
            "cadaver", "water_stone", "cactus", "dead_tree"]
PLAYER_COLORS = ["#00e3e3", "#cf6363", "#df7fef", "#efef8f"]


def _terrain_value(label):
    return "water" if label == "water" else int(label.split()[0])


def _terrain_label(value):
    if value == "water":
        return "water"
    for lab in S1_TERRAINS[1:]:
        if int(lab.split()[0]) == int(value):
            return lab
    return S1_TERRAINS[6]


class WaresDialog(tk.Toplevel):
    """Edit castle stock and serfs of one player."""

    def __init__(self, master, setup: PlayerSetup, consume_tools: bool, on_ok):
        super().__init__(master)
        self.title(f"Player {setup.index + 1}: castle stock and serfs")
        self.transient(master)
        self.on_ok = on_ok
        self.setup = setup
        base = copy.deepcopy(setup)
        base.wares = {}
        plan = plan_castle(base, (0, 0), consume_tools)
        self.base_stock = plan.stock
        frm = ttk.Frame(self, padding=8)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=f"Stock after supplies level {setup.supplies}, emergency reserve "
                            f"(planks {plan.reserve[0]}, stone {plan.reserve[1]}) and tool use. "
                            "Changed values are saved as overrides.", wraplength=520).grid(row=0, column=0, columnspan=8, sticky="w")
        self.vars = {}
        for i, name in enumerate(RESOURCES):
            r, c = 1 + i % 13, (i // 13) * 2
            ttk.Label(frm, text=name).grid(row=r, column=c, sticky="e", padx=(8, 2))
            v = tk.IntVar(value=setup.wares.get(name, self.base_stock[i]))
            ttk.Spinbox(frm, from_=0, to=9999, width=6, textvariable=v).grid(row=r, column=c + 1, sticky="w")
            self.vars[name] = v
        ttk.Separator(frm).grid(row=15, column=0, columnspan=8, sticky="ew", pady=6)
        ttk.Label(frm, text="Serfs in the castle (the inventory transporter is always added)").grid(row=16, column=0, columnspan=8, sticky="w")
        cur = dict(setup.serfs if setup.serfs is not None else DEFAULT_SERFS)
        self.svars = {}
        names = [n for n in SERF_TYPES if n not in ("transporter_inventory", "transporter")]
        for i, name in enumerate(names):
            r, c = 17 + i % 13, (i // 13) * 2
            ttk.Label(frm, text=name).grid(row=r, column=c, sticky="e", padx=(8, 2))
            v = tk.IntVar(value=cur.get(name, 0))
            ttk.Spinbox(frm, from_=0, to=500, width=6, textvariable=v).grid(row=r, column=c + 1, sticky="w")
            self.svars[name] = v
        bf = ttk.Frame(frm)
        bf.grid(row=31, column=0, columnspan=8, pady=8, sticky="e")
        ttk.Button(bf, text="Reset to S1 default", command=self.reset).pack(side="left", padx=4)
        ttk.Button(bf, text="Cancel", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(bf, text="OK", command=self.ok).pack(side="left", padx=4)

    def reset(self):
        for i, name in enumerate(RESOURCES):
            self.vars[name].set(self.base_stock[i])
        d = dict(DEFAULT_SERFS)
        for name, v in self.svars.items():
            v.set(d.get(name, 0))

    def ok(self):
        wares = {}
        for i, name in enumerate(RESOURCES):
            try:
                n = int(self.vars[name].get())
            except (tk.TclError, ValueError):
                continue
            if n != self.base_stock[i]:
                wares[name] = n
        order = [n for n, _ in DEFAULT_SERFS] + [n for n in self.svars if n not in dict(DEFAULT_SERFS)]
        serfs = []
        for name in order:
            try:
                n = int(self.svars[name].get())
            except (tk.TclError, ValueError):
                n = 0
            if n:
                serfs.append([name, n])
        default = [list(x) for x in DEFAULT_SERFS]
        self.on_ok(wares, None if serfs == default else serfs)
        self.destroy()


class MappingDialog(tk.Toplevel):
    """Edit terrain/object rules for the codes present in the loaded map."""

    def __init__(self, master, s2: S2Map, mapping: dict, on_ok):
        super().__init__(master)
        self.title("Terrain and object mapping")
        self.transient(master)
        self.mapping = copy.deepcopy(mapping)
        self.on_ok = on_ok
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        # terrain
        tc = Counter()
        for blk in ("terrain1", "terrain2"):
            tc.update(b & 0x3F for b in s2.blocks[blk])
        f1 = self._scrolled(nb, "Terrain")
        self.tvars = {}
        tmap = self.mapping.setdefault("terrain", {})
        for r, (code, n) in enumerate(sorted(tc.items())):
            key = f"0x{code:02X}"
            e = tmap.get(key, {"name": "?", "s1": self.mapping.get("terrain_default", 5)})
            ttk.Label(f1, text=f"{key} {e.get('name', '?')}  ({n} triangles)").grid(row=r, column=0, sticky="w", padx=4, pady=1)
            v = tk.StringVar(value=_terrain_label(e["s1"]))
            ttk.Combobox(f1, values=S1_TERRAINS, textvariable=v, state="readonly", width=16).grid(row=r, column=1, padx=4)
            self.tvars[key] = (v, e.get("name", "?"))
        # objects
        typ, idx = s2.blocks["obj_type"], s2.blocks["obj_index"]
        trees, env = Counter(), Counter()
        for t, i in zip(typ, idx):
            if t in (0xC4, 0xC5, 0xC6) and (i & 0x30) == 0x30:
                trees[((i >> 6) & 3) + (4 if t == 0xC5 else 0) + (8 if t == 0xC6 else 0)] += 1
            elif t in (0xC8, 0xC9):
                env[i] += 1
        f2 = self._scrolled(nb, "Objects")
        self.ovars = {}
        r = 0
        ttk.Label(f2, text="Trees", font=("", 9, "bold")).grid(row=r, column=0, sticky="w")
        r += 1
        for sp, n in sorted(trees.items()):
            e = self.mapping.setdefault("trees", {}).get(str(sp), {"name": f"tree {sp}", "s1": "tree"})
            ttk.Label(f2, text=f"species {sp} {e.get('name', '')}  ({n})").grid(row=r, column=0, sticky="w", padx=4)
            v = tk.StringVar(value=e["s1"] if isinstance(e, dict) else e)
            ttk.Combobox(f2, values=S1_KINDS, textvariable=v, state="readonly", width=14).grid(row=r, column=1, padx=4)
            self.ovars[("trees", str(sp))] = (v, e.get("name", ""))
            r += 1
        ttk.Label(f2, text="Landscape objects (0xC8)", font=("", 9, "bold")).grid(row=r, column=0, sticky="w", pady=(8, 0))
        r += 1
        for code, n in sorted(env.items()):
            key = f"0x{code:02X}"
            e = self.mapping.setdefault("environment", {}).get(key, {"name": "decoration", "s1": "none"})
            ttk.Label(f2, text=f"{key} {e.get('name', '')}  ({n})").grid(row=r, column=0, sticky="w", padx=4)
            v = tk.StringVar(value=e["s1"] if isinstance(e, dict) else e)
            ttk.Combobox(f2, values=S1_KINDS, textvariable=v, state="readonly", width=14).grid(row=r, column=1, padx=4)
            self.ovars[("environment", key)] = (v, e.get("name", ""))
            r += 1
        # heights / resources
        f3 = ttk.Frame(nb, padding=8)
        nb.add(f3, text="Heights & resources")
        h = self.mapping.setdefault("height", {})
        res = self.mapping.setdefault("resources", {})
        self.nvars = {}
        rows = [("height", "scale", "Height scale ('auto' = 1.25)", h.get("scale", "auto")),
                ("height", "offset", "Height offset", h.get("offset", 0)),
                ("height", "max_slope", "Max slope (S1 maps use 4)", h.get("max_slope", 4)),
                ("resources", "amount_scale", "Mineral amount x (S2 1-7)", res.get("amount_scale", 4)),
                ("resources", "fish_amount", "Fish per water vertex", res.get("fish_amount", 4))]
        for r, (sec, key, label, val) in enumerate(rows):
            ttk.Label(f3, text=label).grid(row=r, column=0, sticky="w", pady=2)
            v = tk.StringVar(value=str(val))
            ttk.Entry(f3, textvariable=v, width=10).grid(row=r, column=1, padx=4)
            self.nvars[(sec, key)] = v
        self.beach = tk.BooleanVar(value=bool(self.mapping.get("beach")))
        ttk.Checkbutton(f3, text="Beach: grass next to water becomes sand-grass", variable=self.beach).grid(row=len(rows), column=0, columnspan=2, sticky="w")
        bf = ttk.Frame(self)
        bf.pack(fill="x", padx=6, pady=6)
        ttk.Button(bf, text="OK", command=self.ok).pack(side="right", padx=4)
        ttk.Button(bf, text="Cancel", command=self.destroy).pack(side="right", padx=4)

    def _scrolled(self, nb, title):
        outer = ttk.Frame(nb)
        nb.add(outer, text=title)
        canvas = tk.Canvas(outer, width=460, height=380, highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return inner

    def ok(self):
        for key, (v, name) in self.tvars.items():
            self.mapping["terrain"][key] = {"name": name, "s1": _terrain_value(v.get())}
        for (sec, key), (v, name) in self.ovars.items():
            self.mapping[sec][key] = {"name": name, "s1": v.get()}
        for (sec, key), v in self.nvars.items():
            val = v.get().strip()
            try:
                val = int(val)
            except ValueError:
                try:
                    val = float(val)
                except ValueError:
                    pass
            self.mapping[sec][key] = val
        self.mapping["beach"] = self.beach.get()
        self.on_ok(self.mapping)
        self.destroy()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("S2 map -> S1 savegame")
        self.s2 = None
        self.map_path = None
        self.game = pipeline.default_game()
        self.mapping = pipeline.default_mapping()
        self.preview_img = None
        self._tmp = tempfile.mkdtemp(prefix="s2s1_")
        self._build()
        self._load_game_into_ui()

    # ---------- layout
    def _build(self):
        top = ttk.Frame(self, padding=6)
        top.pack(fill="x")
        ttk.Button(top, text="Open S2 map...", command=self.open_map).pack(side="left")
        self.info = ttk.Label(top, text="no map loaded")
        self.info.pack(side="left", padx=8)
        ttk.Button(top, text="Load preset...", command=self.load_preset).pack(side="right")
        ttk.Button(top, text="Save preset...", command=self.save_preset).pack(side="right", padx=4)

        body = ttk.Frame(self, padding=6)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))

        mf = ttk.LabelFrame(left, text="Map", padding=6)
        mf.pack(fill="x")
        ttk.Label(mf, text="S1 size").grid(row=0, column=0, sticky="w")
        self.size = tk.StringVar()
        ttk.Combobox(mf, textvariable=self.size, values=["auto", "3 (64x64)", "4 (128x64)", "5 (128x128)", "6 (256x128)",
                                                         "7 (256x256)", "8 (512x256)"], width=14, state="readonly").grid(row=0, column=1, sticky="w")
        ttk.Label(mf, text="Placement").grid(row=1, column=0, sticky="w")
        self.placement = tk.StringVar()
        ttk.Combobox(mf, textvariable=self.placement, values=["center", "top-left", "custom"], width=14, state="readonly").grid(row=1, column=1, sticky="w")
        ttk.Label(mf, text="Offset X,Y").grid(row=2, column=0, sticky="w")
        self.offset = tk.StringVar(value="0,0")
        ttk.Entry(mf, textvariable=self.offset, width=10).grid(row=2, column=1, sticky="w")
        ttk.Label(mf, text="Padding").grid(row=3, column=0, sticky="w")
        self.padding = tk.StringVar()
        ttk.Combobox(mf, textvariable=self.padding, values=["water", "desert", "mountain"], width=14, state="readonly").grid(row=3, column=1, sticky="w")
        ttk.Label(mf, text="Padding height").grid(row=4, column=0, sticky="w")
        self.padh = tk.StringVar()
        ttk.Entry(mf, textvariable=self.padh, width=10).grid(row=4, column=1, sticky="w")
        self.castles = tk.BooleanVar()
        ttk.Checkbutton(mf, text="Pre-place castles at S2 HQs", variable=self.castles).grid(row=5, column=0, columnspan=2, sticky="w")
        self.tools = tk.BooleanVar()
        ttk.Checkbutton(mf, text="Specialists use tools from stock (S1 rule)", variable=self.tools).grid(row=6, column=0, columnspan=2, sticky="w")
        ttk.Button(mf, text="Terrain / object mapping...", command=self.edit_mapping).grid(row=7, column=0, columnspan=2, sticky="ew", pady=(6, 0))

        pf = ttk.LabelFrame(left, text="Players", padding=6)
        pf.pack(fill="x", pady=6)
        heads = ["", "on", "human", "HQ", "face", "supplies", "intel.", "repro.", ""]
        for c, h in enumerate(heads):
            ttk.Label(pf, text=h).grid(row=0, column=c)
        self.prow = []
        for i in range(4):
            tk.Label(pf, text=f" {i + 1} ", bg=PLAYER_COLORS[i]).grid(row=i + 1, column=0, padx=2)
            v = {k: tk.BooleanVar() for k in ("enabled", "human")}
            v.update({k: tk.StringVar() for k in ("hq_slot", "face")})
            v.update({k: tk.IntVar() for k in ("supplies", "intelligence", "reproduction")})
            ttk.Checkbutton(pf, variable=v["enabled"]).grid(row=i + 1, column=1)
            ttk.Checkbutton(pf, variable=v["human"]).grid(row=i + 1, column=2)
            cb = ttk.Combobox(pf, textvariable=v["hq_slot"], values=[str(s) for s in range(7)], width=3, state="readonly")
            cb.grid(row=i + 1, column=3)
            v["hq_combo"] = cb
            ttk.Combobox(pf, textvariable=v["face"], values=FACES, width=16, state="readonly").grid(row=i + 1, column=4)
            ttk.Spinbox(pf, from_=0, to=40, width=4, textvariable=v["supplies"]).grid(row=i + 1, column=5)
            ttk.Spinbox(pf, from_=0, to=40, width=4, textvariable=v["intelligence"]).grid(row=i + 1, column=6)
            ttk.Spinbox(pf, from_=0, to=60, width=4, textvariable=v["reproduction"]).grid(row=i + 1, column=7)
            ttk.Button(pf, text="Wares...", width=8, command=lambda i=i: self.edit_wares(i)).grid(row=i + 1, column=8, padx=2)
            v["wares"], v["serfs"] = {}, None
            self.prow.append(v)

        ef = ttk.LabelFrame(left, text="Export", padding=6)
        ef.pack(fill="x")
        ttk.Label(ef, text="Game folder").grid(row=0, column=0, sticky="w")
        self.outdir = tk.StringVar(value=os.path.join(pipeline.ROOT, "serflings-2.3.0"))
        ttk.Entry(ef, textvariable=self.outdir, width=30).grid(row=0, column=1, sticky="w")
        ttk.Button(ef, text="...", width=3, command=self.pick_dir).grid(row=0, column=2)
        ttk.Label(ef, text="Slot").grid(row=1, column=0, sticky="w")
        self.slot = tk.StringVar()
        self.slot_cb = ttk.Combobox(ef, textvariable=self.slot, width=27, state="readonly")
        self.slot_cb.grid(row=1, column=1, sticky="w")
        ttk.Label(ef, text="Name").grid(row=2, column=0, sticky="w")
        self.name = tk.StringVar()
        ttk.Entry(ef, textvariable=self.name, width=16).grid(row=2, column=1, sticky="w")
        bf = ttk.Frame(ef)
        bf.grid(row=3, column=0, columnspan=3, pady=(6, 0), sticky="ew")
        ttk.Button(bf, text="Preview", command=self.preview).pack(side="left")
        ttk.Button(bf, text="Save file as...", command=self.save_file).pack(side="left", padx=4)
        ttk.Button(bf, text="Install into slot", command=self.install).pack(side="left")
        self.refresh_slots()

        self.canvas = tk.Label(right, text="preview", relief="sunken", width=60, height=25)
        self.canvas.pack(fill="both", expand=True)
        self.log = tk.Text(right, height=8, width=70)
        self.log.pack(fill="x", pady=(6, 0))

    # ---------- config <-> UI
    def _load_game_into_ui(self):
        g = self.game
        m = g.get("map", {})
        size = m.get("size", "auto")
        self.size.set("auto" if size in (None, "auto") else next(s for s in ["3 (64x64)", "4 (128x64)", "5 (128x128)", "6 (256x128)", "7 (256x256)", "8 (512x256)"] if s.startswith(str(size))))
        pl = m.get("placement", "center")
        if isinstance(pl, (list, tuple)):
            self.placement.set("custom")
            self.offset.set(f"{pl[0]},{pl[1]}")
        else:
            self.placement.set(pl)
        self.padding.set(m.get("padding", "water"))
        self.padh.set("" if m.get("padding_height") is None else str(m.get("padding_height")))
        self.castles.set(g.get("place_castles", True))
        self.tools.set(g.get("consume_tools", True))
        players = g.get("players", [])
        for i, v in enumerate(self.prow):
            p = players[i] if i < len(players) else {"enabled": False}
            v["enabled"].set(p.get("enabled", True))
            v["human"].set(p.get("human", False))
            v["hq_slot"].set(str(p.get("hq_slot", i)))
            v["face"].set(FACES[max(0, min(12, int(p.get("face", 0))))])
            v["supplies"].set(p.get("supplies", 20))
            v["intelligence"].set(p.get("intelligence", 20))
            v["reproduction"].set(p.get("reproduction", 30))
            v["wares"] = dict(p.get("wares") or {})
            v["serfs"] = p.get("serfs")

    def _ui_to_game(self) -> dict:
        g = copy.deepcopy(self.game)
        m = g.setdefault("map", {})
        s = self.size.get()
        m["size"] = "auto" if s == "auto" else int(s.split()[0])
        if self.placement.get() == "custom":
            x, y = (int(t) for t in self.offset.get().split(","))
            m["placement"] = [x, y]
        else:
            m["placement"] = self.placement.get()
        m["padding"] = self.padding.get()
        m["padding_height"] = int(self.padh.get()) if self.padh.get().strip() else None
        g["place_castles"] = self.castles.get()
        g["consume_tools"] = self.tools.get()
        g["players"] = []
        for v in self.prow:
            g["players"].append({
                "enabled": v["enabled"].get(), "human": v["human"].get(), "hq_slot": int(v["hq_slot"].get() or 0),
                "face": int(v["face"].get().split()[0]), "supplies": int(v["supplies"].get()),
                "intelligence": int(v["intelligence"].get()), "reproduction": int(v["reproduction"].get()),
                "wares": dict(v["wares"]), "serfs": v["serfs"]})
        return g

    # ---------- actions
    def say(self, text):
        self.log.insert("end", text + "\n")
        self.log.see("end")

    def open_map(self):
        path = filedialog.askopenfilename(filetypes=[("Settlers 2 maps", "*.swd *.wld *.SWD *.WLD"), ("all", "*.*")])
        if not path:
            return
        try:
            self.s2 = S2Map.load(path)
        except Exception as e:
            messagebox.showerror("Error", str(e))
            return
        self.map_path = path
        self.mapping = pipeline.default_mapping(self.s2.landscape_name)
        slots = [str(i) for i, h in enumerate(self.s2.hq) if h]
        for v in self.prow:
            v["hq_combo"]["values"] = slots
        for i, v in enumerate(self.prow):
            if i < len(slots):
                v["hq_slot"].set(slots[i])
            else:
                v["enabled"].set(False)
        self.info.config(text=f"{self.s2.title} - {self.s2.width}x{self.s2.height}, {self.s2.landscape_name}, HQ slots {', '.join(slots)}")
        self.name.set(self.s2.title.upper()[:14])
        if self.s2.landscape_name != "greenland":
            self.say(f"note: no preset for {self.s2.landscape_name}; using the greenland mapping - check the terrain mapping")
        p = os.path.join(self._tmp, "s2.png")
        render_s2(self.s2, p, scale=4)
        self._show(p)
        self.say(f"loaded {path}")

    def _show(self, png):
        try:
            img = tk.PhotoImage(file=png)
            w = img.width()
            if w > 640:
                img = img.subsample(max(1, w // 640 + 1))
            self.preview_img = img
            self.canvas.config(image=img, text="", width=0, height=0)
        except tk.TclError as e:
            self.say(f"preview failed: {e}")

    def _convert(self):
        if not self.s2:
            messagebox.showinfo("No map", "Open an S2 map first.")
            return None
        try:
            g = self._ui_to_game()
            save, conv, warnings = pipeline.run(self.s2, g, self.mapping)
        except Exception as e:
            messagebox.showerror("Conversion failed", str(e))
            return None
        for w in warnings:
            self.say("warning: " + w)
        castles = [conv.hq[p["hq_slot"]] for p in g["players"] if p["enabled"] and g["place_castles"] and conv.hq[p["hq_slot"]]]
        p = os.path.join(self._tmp, "s1.png")
        render_s1(save.map, p, scale=4 if save.map.cols <= 128 else 2, castles=castles)
        self._show(p)
        self.say(f"S1 map size {conv.size} ({save.map.cols}x{save.map.rows}), offset {conv.offset}")
        return save

    def preview(self):
        self._convert()

    def save_file(self):
        save = self._convert()
        if not save:
            return
        path = filedialog.asksaveasfilename(defaultextension=".DS", initialfile="SAVE9.DS")
        if path:
            save.save(path)
            self.say(f"wrote {path}")

    def install(self):
        save = self._convert()
        if not save:
            return
        folder = self.outdir.get()
        if not os.path.isdir(folder):
            messagebox.showerror("Error", f"folder not found: {folder}")
            return
        slot = int(self.slot.get().split(":")[0]) if self.slot.get() else 9
        entries = read_archive(os.path.join(folder, "ARCHIV.DS"))
        if entries[slot] and not messagebox.askyesno("Overwrite?", f"Slot {slot} contains '{entries[slot]}'. Overwrite?"):
            return
        install_save(folder, slot, self.name.get() or "S2 MAP", save.to_bytes())
        self.say(f"installed into slot {slot} of {folder}")
        self.refresh_slots(slot)

    def refresh_slots(self, keep=None):
        entries = read_archive(os.path.join(self.outdir.get(), "ARCHIV.DS"))
        vals = [f"{i}: {n or '(free)'}" for i, n in enumerate(entries)]
        self.slot_cb["values"] = vals
        if keep is None:
            free = [i for i, n in enumerate(entries) if not n]
            keep = free[0] if free else 9
        self.slot.set(vals[keep])

    def pick_dir(self):
        d = filedialog.askdirectory(initialdir=self.outdir.get())
        if d:
            self.outdir.set(d)
            self.refresh_slots()

    def edit_wares(self, i):
        g = self._ui_to_game()
        p = g["players"][i]
        serfs = p["serfs"]
        setup = PlayerSetup(i, p["human"], p["hq_slot"], p["face"], p["supplies"], p["intelligence"],
                            p["reproduction"], dict(p["wares"]), [tuple(x) for x in serfs] if serfs else None)

        def done(wares, serfs):
            self.prow[i]["wares"] = wares
            self.prow[i]["serfs"] = serfs
            self.say(f"player {i + 1}: {len(wares)} ware overrides" + (", custom serfs" if serfs else ""))

        WaresDialog(self, setup, self.tools.get(), done)

    def edit_mapping(self):
        if not self.s2:
            messagebox.showinfo("No map", "Open an S2 map first (the dialog lists the codes used by the map).")
            return

        def done(m):
            self.mapping = m
            self.say("mapping updated")

        MappingDialog(self, self.s2, self.mapping, done)

    def save_preset(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", initialdir=pipeline.PRESETS,
                                            filetypes=[("JSON", "*.json")])
        if not path:
            return
        data = {"game": self._ui_to_game(), "mapping": self.mapping}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        self.say(f"preset saved: {path}")

    def load_preset(self):
        path = filedialog.askopenfilename(initialdir=pipeline.PRESETS, filetypes=[("JSON", "*.json")])
        if not path:
            return
        data = pipeline.load_json(path)
        if "game" in data or "mapping" in data:
            if "game" in data:
                self.game = pipeline.deep_merge(pipeline.default_game(), data["game"])
            if "mapping" in data:
                self.mapping = data["mapping"]
        elif "terrain" in data:
            self.mapping = data
        else:
            self.game = pipeline.deep_merge(pipeline.default_game(), data)
        self._load_game_into_ui()
        self.say(f"preset loaded: {path}")


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
