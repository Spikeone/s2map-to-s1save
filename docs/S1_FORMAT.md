# Settlers 1 savegame format (as used by s2s1)

Little endian throughout. Sources: Freeserf's loader, Serflings 2.3.0 bytecode
(`net.simpleguide.game.serflings.q.a.c` loads, `q.a.e` saves), and diffs of real
saves in `templates/`.

## Files
* `SAVE0.DS` … `SAVE9.DS`: one game each.
* `ARCHIV.DS`: 10 × 16 bytes: 14 name chars (uppercase, space padded), `0xFF`, used flag (1).
  Free slots hold `"     FREI     "`.

## SAVEn.DS layout
| offset | size | content |
|---|---|---|
| 0 | 250 | header |
| 250 | 4 × 8628 | player records |
| 34762 | 8 × cols × rows | map, row by row: 4·cols bytes pass A, then 4·cols bytes pass B |
| … | | serf table (16 B records), flag table (70 B), building table (18 B), inventory table (120 B) |

Each table is a presence bitmap of `4·ceil(max/32)` bytes (MSB first) followed by the
records of the set entries. `max` comes from the header. Index 0 of the serf, flag and building tables is a dummy entry.

### Map sizes
`cols = 2^(5 + n/2)`, `rows = 2^(5 + (n-1)/2)`: 3 = 64×64, 4 = 128×64, 5 = 128×128,
6 = 256×128, 7 = 256×256, 8 = 512×256. Serflings loads 3 to 10 and is stable up to 8.

### Header
| offset | meaning |
|---|---|
| 0–67 | geometry constants (`s1save.geometry_header`): pos mask, steps, row/col masks, tile count, cols−1, rows−1, cols/2, rows/2, … |
| 74 | game type (2 = free game) |
| 78, 100 | game tick |
| 84–89 | RNG state |
| 90/92/94/174 | max flag / building / serf / inventory index (= table slot counts) |
| 96 | next index, 98 flag search counter |
| 120 | map regions = tiles / 1024 |
| 128–135 | password / mission name |
| 136, 190 | map size |
| 138–143 | map seed |
| 144/148/152/156 | per player 0–3: face, intelligence, supplies, reproduction (setup) |
| 160/162 | human supplies / reproduction |
| 176 | serfs left = regions·500 − max serf index |
| 182 | regions·500 − (regions·500/8)·players |
| 184 | total gold on the map at start |
| 192 | table by size: 16, 30, 55, 90, 150, 220, 350, 500, 730, 1000, 1380 |
| 194/196 | max building / flag index (copies) |
| 198 | serfs per player = regions·500/8 |
| 200 | gold morale factor = players · 10240 |
| 206 | (cols−1)·4 |

### Map tile
* **Pass A:**
  * byte 0: paths, bits 0–5 per direction. Bit 6 is set on building tiles, bit 7 on flag tiles.
  * byte 1: height (bits 0–4); bit 7 marks the tile as owned, with the owner in bits 5–6.
  * byte 2: type_up (high nibble) and type_down (low nibble).
  * byte 3: object, bits 0–6.
* **Pass B:**
  * bytes 0–1: object index for flags and buildings (objects 1–4). Otherwise byte 0 holds the mineral (bits 5–7) and amount (bits 0–4), and byte 1 is 0. Fish is mineral 0 on water.
  * bytes 2–3: serf index.
* **Directions:** Right (1,0), DownRight (1,1), Down (0,1), Left, UpLeft, Up.
* **Triangles:** type_up = {P, Down, DownRight}; type_down = {P, Right, DownRight}.
* **Terrain:** 0–3 water (0 deep, 3 coast), 4 beach grass, 5–7 grass, 8–10 desert, 11–13 mountain, 14–15 snow.
* **Constraint:** neighbour heights differ by ≤ 4 in original maps. Above 8, Serflings' shading table overflows.

### Fresh castle (what S1/Serflings creates)
* **Building** (type 24): byte 5 = 0x50 (active, holder); stock bytes = FF FF; byte 14 = u32 inventory index × 120.
* **Flag** at DownRight of the castle:
  * byte 3 = owner<<6, byte 4 = 0x40
  * UpLeft endpoint (offset 52) = building index × 18
  * byte 66 = 0xC0, byte 68 = 0x80
* **Inventory:** stock = supplies preset − emergency reserve (min(7, planks), min(2, stone)) − tools used by the specialists. `serfs[type]` = the highest idle serf index of that type; generic count at offset 64.
* **Serfs:**
  * 1 inventory transporter (type 4, state 12)
  * 5 generic
  * 3 Knight0
  * toolmaker, lumberjack, sawmiller, stonecutter, digger, builder, fisher
  * 2 geologists, 2 miners

  All serfs except the transporter are state 1 (idle in stock), with the inventory index at byte 14.
* **Land:** a hex disk of radius 8 (217 tiles). The castle and its 6 neighbours are levelled to one height.
* **Player record:**
  * serf counts at 70; the inventory transporter counts as type 0
  * flags: byte 130 |= 1, byte 131 |= 2
  * 380/382 castle x/y; 384 = 0, 386 = 7
  * 388/390/392 castle building / flag / inventory index
  * 402 land count, 406 building score 20, 410 military score (knights)
  * 414 tick, 416/418 reproduction counter/reset = (60 − r) · 50
  * 482 supplies, 483 = 0 (castle placed), 484/485 reserve planks/stone, 494 = 1
* **Human vs AI:**
  * After a human places the castle, byte 131 |= 0x02.
  * After the AI places it, byte 131 |= 0x08, and the AI state machine moves on. Its phase is at 564 (Serflings `ay`), its countdown at 566 (`az`):
    * 0: search for a castle site (only after tick 2000)
    * 1: castle built, count `az` down from 24
    * 2: economy
  * A pre-placed AI castle must start in phase 1. Otherwise the AI stays in phase 0 and never builds.
* **Unused player slot:** all zero except index = 0xFFFF and byte 517 = 4.

## Settlers 2 (.SWD/.WLD)
* **Header:**
  * "WORLD_V1.0" signature, title (20), width/height at 0x1E
  * landscape at 0x22, players at 0x23, author at 0x24
  * HQ x/y arrays at 0x38/0x46
* **Blocks:** 14 blocks of w·h bytes follow at 0x930, each with a 16-byte header. Their contents: heights, terrain1 {P, SW, SE}, terrain2 {P, E, SE}, roads, object index, object type, animals, …, resources, shading, …
* **Grid:** odd rows are shifted right by half a node. The S1 position is `X = x + (y+1)//2`, `Y = y`.
* **Objects:**
  * Trees: type 0xC4/0xC5/0xC6, species = (index>>6)&3 (+4 for 0xC5, +8 for 0xC6).
  * Granite: 0xCC/0xCD, size 1–6.
  * Landscape objects: 0xC8.
  * HQ: 0x80, with the player number as the index.
* **Resources:** 0x41–47 coal, 0x49–4F iron, 0x51–57 gold, 0x59–5F granite, 0x81–8F fish, 0x20/0x21 groundwater.
