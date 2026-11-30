import copy
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from s2s1 import pipeline  # noqa: E402
from s2s1.convert import ConvertResult, DIRS  # noqa: E402
from s2s1.game import PlayerSetup, R, build_save, supplies_stock  # noqa: E402
from s2s1.s1save import S1Save, geometry_header, u16  # noqa: E402
from s2s1.swd import S2Map  # noqa: E402

T = os.path.join(ROOT, "templates")
SAVES = [os.path.join(T, d, f) for d in ("serflings", "history") if os.path.isdir(os.path.join(T, d))
         for f in sorted(os.listdir(os.path.join(T, d))) if f.upper().startswith(("SAVE", "FRESH", "CASTLE", "ROADS"))]
MAP = os.path.join(ROOT, "AKARTE03-fix.swd")
SERFLINGS = os.path.join(ROOT, "serflings-2.3.0")
JAVA = os.path.join(SERFLINGS, "jre", "bin", "java.exe")


def max_slope(m):
    worst = 0
    for y in range(m.rows):
        for x in range(m.cols):
            h = m.height(y * m.cols + x)
            for dx, dy in DIRS[:3]:
                worst = max(worst, abs(h - m.height(m.pos(x + dx, y + dy))))
    return worst


class TestS1Format(unittest.TestCase):
    def test_roundtrip_templates(self):
        self.assertTrue(SAVES)
        for path in SAVES:
            with open(path, "rb") as f:
                data = f.read()
            self.assertEqual(S1Save.parse(data).to_bytes(), data, path)

    def test_geometry_header(self):
        for path in SAVES:
            s = S1Save.load(path)
            self.assertEqual(geometry_header(s.map_size), bytes(s.header[:68]), path)

    def test_supplies_formula_matches_castle_save(self):
        # CASTLE.DS: human supplies 2, default serfs -> this exact stock
        ref = S1Save.load(os.path.join(T, "serflings", "CASTLE.DS"))
        inv = ref.tables["inventory"][0]
        stock = [u16(inv, 6 + 2 * j) for j in range(26)]
        from s2s1.game import plan_castle
        plan = plan_castle(PlayerSetup(0, True, 0, 0, 2, 0, 11), (0, 0))
        self.assertEqual(plan.stock, stock)
        self.assertEqual(plan.reserve, (7, 2))
        self.assertEqual(supplies_stock(0)[R["sword"]], 10)
        self.assertEqual(supplies_stock(40)[R["plank"]], 200)

    def test_castle_matches_serflings(self):
        ref = S1Save.load(os.path.join(T, "serflings", "CASTLE.DS"))
        tpl = S1Save.load(pipeline.DEFAULT_TEMPLATE)
        conv = ConvertResult(copy.deepcopy(ref.map), 8, (0, 0), [(509, 253)], [])
        s, _ = build_save(tpl, conv, [PlayerSetup(0, True, 0, 0, 2, 0, 11)])
        mask_tick = lambda r: bytes(r[:8]) + bytes(r[10:])   # serf tick differs
        for name in ("building", "inventory"):
            self.assertEqual(s.tables[name], ref.tables[name], name)
        self.assertEqual({k: mask_tick(v) for k, v in s.tables["serf"].items()},
                         {k: mask_tick(v) for k, v in ref.tables["serf"].items()})
        self.assertEqual(s.tables["flag"][1][2:], ref.tables["flag"][1][2:])
        self.assertEqual(s.map.to_bytes(), ref.map.to_bytes())
        diff = [o for o in range(8628) if s.players[0][o] != ref.players[0][o]]
        self.assertTrue(set(diff) <= {414, 415, 416, 417}, diff)


@unittest.skipUnless(os.path.exists(MAP), "sample map missing")
class TestConversion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s2 = S2Map.load(MAP)

    def test_swd_header(self):
        self.assertEqual((self.s2.width, self.s2.height), (96, 96))
        self.assertEqual(self.s2.hq[:4], [(20, 26), (77, 27), (20, 77), (82, 63)])

    def variants(self):
        base = pipeline.default_game()
        yield "default", base
        g = copy.deepcopy(base); g["map"]["placement"] = "top-left"; g["map"]["padding"] = "mountain"
        yield "topleft-mountain", g
        g = copy.deepcopy(base); g["map"]["padding"] = "desert"; g["players"][2]["enabled"] = False
        g["players"][3]["enabled"] = False
        yield "desert-2players", g
        g = copy.deepcopy(base); g["place_castles"] = False
        yield "no-castles", g
        g = copy.deepcopy(base); g["map"]["size"] = 6; g["players"][1]["wares"] = {"plank": 500, "gold_bar": 50}
        g["players"][0]["serfs"] = [["generic", 20], ["knight0", 10], ["builder", 3]]
        yield "size6-custom", g

    def test_variants(self):
        mapping = pipeline.default_mapping()
        out = tempfile.mkdtemp(prefix="s2s1test_")
        try:
            files = []
            for name, g in self.variants():
                save, conv, _ = pipeline.run(self.s2, g, mapping)
                data = save.to_bytes()
                self.assertEqual(S1Save.parse(data).to_bytes(), data)
                self.assertLessEqual(max_slope(save.map), 4, name)
                p = os.path.join(out, f"{name}.DS")
                with open(p, "wb") as f:
                    f.write(data)
                files.append(p)
            if os.path.exists(JAVA) and os.path.exists(os.path.join(ROOT, "tools", "LoadCheck.class")):
                rt = os.path.join(out, "rt")
                r = subprocess.run([JAVA, "-cp", "lib/*;../tools", "LoadCheck", rt] + files,
                                   cwd=SERFLINGS, capture_output=True, text=True, timeout=300)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(r.stdout.count("OK "), len(files), r.stdout)
                for i, p in enumerate(files):
                    with open(os.path.join(rt, f"SAVE{i}.DS"), "rb") as f1, open(p, "rb") as f2:
                        self.assertEqual(f1.read(), f2.read(), f"Serflings changed {p}")
        finally:
            shutil.rmtree(out, ignore_errors=True)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_web_version_matches_python(self):
        """The browser port (web/js) must produce byte-identical saves."""
        import json
        mapping = pipeline.default_mapping()
        out = tempfile.mkdtemp(prefix="s2s1web_")
        try:
            mp = os.path.join(out, "mapping.json")
            with open(mp, "w") as f:
                json.dump(mapping, f)
            variants = list(self.variants())
            g = pipeline.default_game(); g["players"][1]["wares"] = {"plank": 99}
            variants.append(("wares", g))
            m2 = copy.deepcopy(mapping); m2["beach"] = True; m2["environment"]["0x02"] = {"s1": "cactus"}
            m2["height"]["scale"] = 1.0
            for name, g in variants + [("mapping", pipeline.default_game())]:
                mapping_used = m2 if name == "mapping" else mapping
                gp, op = os.path.join(out, f"{name}.json"), os.path.join(out, f"{name}.js.DS")
                with open(gp, "w") as f:
                    json.dump(g, f)
                with open(os.path.join(out, "m_used.json"), "w") as f:
                    json.dump(mapping_used, f)
                r = subprocess.run(["node", os.path.join(ROOT, "web", "test", "convert_node.js"), MAP, gp,
                                    os.path.join(out, "m_used.json"), op], capture_output=True, text=True, timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr)
                py, _, _ = pipeline.run(self.s2, g, mapping_used)
                with open(op, "rb") as f:
                    self.assertEqual(f.read(), py.to_bytes(), f"web output differs for variant {name}")
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_web_data_up_to_date(self):
        """web/js/data.js must match presets + template (run tools/build_web.py)."""
        import base64, json, re
        with open(os.path.join(ROOT, "web", "js", "data.js"), encoding="utf-8") as f:
            text = f.read()
        mapping = json.loads(re.search(r"MAPPING_GREENLAND = (\{.*?\});\nexport", text, re.S).group(1))
        game = json.loads(re.search(r"GAME_DEFAULT = (\{.*\});", text, re.S).group(1))
        self.assertEqual(mapping, pipeline.default_mapping())
        self.assertEqual(game, pipeline.default_game())
        blob = base64.b64decode(re.search(r'TEMPLATE_B64 = "([^"]+)"', text).group(1))
        t = S1Save.load(pipeline.DEFAULT_TEMPLATE)
        self.assertEqual(blob[:250], bytes(t.header))

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, "tools", "TickRun.class")) and os.path.exists(JAVA),
                         "Serflings / TickRun not available")
    def test_ai_players_build(self):
        """Run Serflings' game logic headless: every AI player must start building."""
        g = pipeline.default_game()
        save, _, _ = pipeline.run(self.s2, g, pipeline.default_mapping())
        out = tempfile.mkdtemp(prefix="s2s1ai_")
        try:
            src = os.path.join(out, "in.DS")
            with open(src, "wb") as f:
                f.write(save.to_bytes())
            r = subprocess.run([JAVA, "-Djava.awt.headless=true", "-cp", "lib/*;../tools", "TickRun",
                                src, os.path.join(out, "rt"), "c", "20000"],
                               cwd=SERFLINGS, capture_output=True, text=True, timeout=600)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            after = S1Save.load(os.path.join(out, "rt", "SAVE0.DS"))
            for p in g["players"]:
                if p["enabled"] and not p["human"]:
                    idx = g["players"].index(p)
                    n = sum(1 for i, b in after.tables["building"].items()
                            if i and (b[4] & 3) == idx and (b[4] >> 2) & 31 != 24)
                    self.assertGreaterEqual(n, 3, f"AI player {idx} built only {n} buildings")
        finally:
            shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
