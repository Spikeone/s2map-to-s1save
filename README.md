# s2s1: Settlers 2 maps → Settlers 1 savegames

Build a map in the Settlers 2 editor (`.SWD` / `.WLD`) and play it in Settlers 1.
The converter writes an original-format S1 savegame (`SAVEn.DS` plus `ARCHIV.DS`):
* **Map:** the converted terrain, heights, trees, stones and resources.
* **Castles:** placed at the S2 HQ positions (optional).
* **Castle contents:** configurable stock (wares) and serfs per player.

Target: Serflings 2.3.0. The files use the original
S1 format, so the original game should read them too (not tested).

Python 3.10+ standard library only. No installation needed.

## Web app
**https://spikeone.github.io/s2map-to-s1save/**: open an S2 map, adjust players, wares and
mapping, and download `SAVEn.DS` + `ARCHIV.DS`. It runs entirely in the browser; no file is uploaded.

The web version (`web/`, plain JavaScript, no build step) is a port of the Python package. The test
suite checks that both produce byte-identical saves. After changing a preset, run
`python tools/build_web.py` to regenerate `web/js/data.js`. To test locally, run
`python -m http.server 8765 --directory web` and open http://localhost:8765.

## Quick start (Python)
```powershell
python -m s2s1 gui
```
Then:
1. Open the S2 map.
2. Check the players, wares and mapping.
3. Choose the Serflings folder and a slot, then click **Install into slot**.
4. In Serflings, choose *Load game*.

Command line:
```powershell
python -m s2s1 info AKARTE03-fix.swd
python -m s2s1 convert AKARTE03-fix.swd --out serflings-2.3.0 --slot 4 --name "GRUENE INSEL" --png preview.png
python -m s2s1 convert MAP.SWD --config my_game.json --mapping my_mapping.json --out-file SAVE5.DS
python -m s2s1 slots serflings-2.3.0
```
Options: `--placement center|top-left|X,Y`, `--padding water|desert|mountain`,
`--size 3..8`, `--no-castles` (players place castles themselves, as in a normal S1 start).

## Map size and placement
S1 maps are power-of-two sized and wrap around (torus):

| size | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|
| tiles | 64×64 | 128×64 | 128×128 | 256×128 | 256×256 | 512×256 |

The smallest size that fits is chosen by default, so a 96×96 map goes into 128×128. The rest is
padding:
* `water`: deep water, no fish. Nobody can walk across the wrap seam.
* `desert`: walkable.
* `mountain`: walkable, with no minerals.

With desert or mountain padding, the opposite map edges are connected through the wrap.

S2 rows are offset, while S1 uses a sheared grid. The converter shears the map (`X = x + (y+1)/2`),
so the shapes look the same in S1.

## Presets (JSON)
* `presets/game_default.json`:
  * map settings and castles on/off
  * per player: human/AI, S2 HQ slot, face, supplies (0–40), intelligence, reproduction
  * `wares` overrides (castle stock after tool use), `serfs` list
* `presets/mapping_greenland.json`: rules for terrain, height, trees, landscape objects and
  resources. Example: `"0x0F": {"name": "flower meadow", "s1": 5}`, or plants → `"none"`.

The GUI's *Save preset* writes both files into one JSON (`{"game": …, "mapping": …}`), and
`--config`/`--mapping` merge over the defaults.

### Default conversion rules (greenland)
* **Terrain:**
  * meadows → grass; savannah and steppe → dry grass; mountain meadow → high grass
  * mountains 1–4 → S1 mountain (where mines go)
  * snow → snow; desert → desert; lava → desert
  * swamp and water → water, with depth from the distance to the coast
* **Heights:** ×1.25 (S2 5 px per step, S1 4 px), then limited to a slope of 4. Original S1 maps never exceed 4, and Serflings crashes above 8.
* **Trees:** pine, cypress and fir → pine; birch, oak and cherry → tree; palms and pineapple → palm.
* **Granite:** size 1–6 → stone (full to small).
* **Landscape objects** (names from [settlers2.net](https://settlers2.net/documentation/objects/)):
  * cactus 0x0C/0x0D → cactus
  * bones 0x07/0x08 → skeleton
  * dead tree 0x06 → dead tree; trunk 0x05 → stub
  * stone in water 0x0B → water stone
  * mushrooms, small stones, pebbles, flowers, bushes, shrubs and grass → none
  * Unlike in S2, these S1 objects block building spots.
* **Resources:** coal, iron, gold and granite 1–7 → S1 amount ×4. Fish → 4 per water vertex.

## How it was verified
* Reading and writing reproduces every reference save byte for byte.
* A castle built by the converter matches a castle placed in Serflings record for record (`templates/serflings/CASTLE.DS`).
* `tools/LoadCheck.java` loads generated saves with **Serflings' own loader** and writes them back with Serflings' saver. The result must be byte-identical.
* `tools/TickRun.java` runs Serflings' game logic headless for N ticks. The tests check that every AI player starts building on a converted map.
* Run all checks with `python -m unittest discover -s tests` (needs `serflings-2.3.0/` and the compiled tools for the Serflings part):
  ```powershell
  & "C:\Program Files\Java\jdk-23\bin\javac.exe" --release 17 -cp "serflings-2.3.0/lib/*" -d tools tools/LoadCheck.java tools/TickRun.java
  ```

## Limitations
* Only the greenland mapping is tuned. Wasteland and winter maps use it as a fallback; adjust the terrain mapping for them.
* Up to 4 players (S1 limit). Which S2 HQ each player gets is configurable.
* AI players with pre-placed castles are checked with a 20000-tick headless simulation, not yet by long play sessions.
* The S1 "intelligence" setting is written to the game setup only. AI internals are kept from the template.

Format notes: [docs/S1_FORMAT.md](docs/S1_FORMAT.md).
