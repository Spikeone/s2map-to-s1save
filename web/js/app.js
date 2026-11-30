import { S2Map } from "./swd.js";
import { run, defaultGame, defaultMapping, archiveBytes, clone, deepMerge } from "./pipeline.js";
import { RESOURCES, SERF_TYPES, DEFAULT_SERFS, planCastle } from "./game.js";
import { renderS1, renderS2, PLAYER_COLORS } from "./preview.js";

const FACES = ["Human / none", "Lady Amalie", "Kumpy Onefinger", "Balduin", "Frollin", "Kallina", "Rasparuk",
  "Count Aldaba", "King Rolph VII", "Homen Doublehorn", "Sollok", "Player A", "Player B"];
const S1_TERRAINS = [["water", "water (depth by coast)"], [0, "0 water deep"], [1, "1 water"], [2, "2 water"],
  [3, "3 water coast"], [4, "4 grass beach"], [5, "5 grass"], [6, "6 grass high"], [7, "7 grass dry"],
  [8, "8 desert"], [9, "9 desert"], [10, "10 desert"], [11, "11 mountain"], [12, "12 mountain"],
  [13, "13 mountain"], [14, "14 snow"], [15, "15 snow"]];
const S1_KINDS = ["none", "tree", "pine", "palm", "stone", "sandstone", "cross", "stub", "rock", "ruin",
  "cadaver", "water_stone", "cactus", "dead_tree"];
const PRETTY = (s) => s.replace(/_/g, " ");

const $ = (id) => document.getElementById(id);
const state = { s2: null, fileName: "", game: defaultGame(), mapping: defaultMapping(), result: null, archiv: null };
let renderTimer = null;

// ---------------------------------------------------------------- loading
async function loadFile(file) {
  if (!file) return;
  try {
    const s2 = S2Map.parse(new Uint8Array(await file.arrayBuffer()));
    pendingNotes = [];
    state.s2 = s2;
    state.fileName = file.name;
    const slots = s2.hq.map((h, i) => (h ? i : null)).filter((i) => i !== null);
    $("mapinfo").hidden = false;
    $("mapinfo").innerHTML = `<strong>${esc(s2.title || file.name)}</strong> · ${s2.width}×${s2.height} · ${esc(s2.landscapeName)}` +
      (s2.author ? ` · by ${esc(s2.author)}` : "") + ` · HQ slots: ${slots.join(", ") || "none"}`;
    if (s2.landscapeName !== "greenland")
      note(`No preset for ${s2.landscapeName} yet - the greenland mapping is used. Check the terrain mapping.`);
    // assign HQ slots to players in order
    state.game.players.forEach((p, i) => {
      if (i < slots.length) { p.hq_slot = slots[i]; p.enabled = true; } else p.enabled = false;
    });
    if (!slots.length) state.game.place_castles = false;
    $("name").value = slotName(s2.title || file.name.replace(/\.[^.]+$/, ""));
    for (const id of ["step-setup", "step-preview"]) $(id).hidden = false;
    renderS2($("cv-s2"), s2, 4);
    syncUI();
    update();
  } catch (e) {
    alert(`Could not read the map: ${e.message}`);
  }
}

/** S1 slot names: 14 chars of uppercase ASCII. */
export function slotName(s) {
  const t = { "Ä": "AE", "Ö": "OE", "Ü": "UE", "ä": "AE", "ö": "OE", "ü": "UE", "ß": "SS" };
  return s.replace(/[ÄÖÜäöüß]/g, (c) => t[c]).normalize("NFD").replace(/[^\x20-\x7e]/g, "").toUpperCase().slice(0, 14);
}

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
let pendingNotes = [];
const note = (t) => pendingNotes.push(t);

// ---------------------------------------------------------------- UI <-> state
function syncUI() {
  const g = state.game, m = g.map;
  $("size").value = String(m.size ?? "auto");
  if (Array.isArray(m.placement)) { $("placement").value = "custom"; $("ox").value = m.placement[0]; $("oy").value = m.placement[1]; }
  else $("placement").value = m.placement || "center";
  $("offset-row").hidden = $("placement").value !== "custom";
  $("padding").value = m.padding || "water";
  $("padh").value = m.padding_height ?? "";
  $("castles").checked = g.place_castles ?? true;
  $("tools").checked = g.consume_tools ?? true;
  renderPlayers();
}

function readUI() {
  const g = state.game;
  const size = $("size").value;
  g.map.size = size === "auto" ? "auto" : Number(size);
  const pl = $("placement").value;
  g.map.placement = pl === "custom" ? [Number($("ox").value) || 0, Number($("oy").value) || 0] : pl;
  $("offset-row").hidden = pl !== "custom";
  g.map.padding = $("padding").value;
  g.map.padding_height = $("padh").value === "" ? null : Math.max(0, Math.min(31, Number($("padh").value)));
  g.place_castles = $("castles").checked;
  g.consume_tools = $("tools").checked;
}

function renderPlayers() {
  const tb = $("players");
  tb.innerHTML = "";
  const slots = state.s2 ? state.s2.hq.map((h, i) => (h ? i : null)).filter((i) => i !== null) : [0, 1, 2, 3];
  state.game.players.forEach((p, i) => {
    const tr = document.createElement("tr");
    if (!p.enabled) tr.className = "off";
    const c = PLAYER_COLORS[i];
    tr.innerHTML = `
      <td><span class="swatch" style="background:rgb(${c.join(",")})">${i + 1}</span></td>
      <td><input type="checkbox" data-k="enabled" ${p.enabled ? "checked" : ""} aria-label="Player ${i + 1} enabled"></td>
      <td><input type="checkbox" data-k="human" ${p.human ? "checked" : ""} aria-label="Player ${i + 1} human"></td>
      <td><select data-k="hq_slot" aria-label="HQ slot">${slots.map((s) => `<option value="${s}" ${s === p.hq_slot ? "selected" : ""}>${s}</option>`).join("")}</select></td>
      <td><select data-k="face" aria-label="Character">${FACES.map((f, k) => `<option value="${k}" ${k === p.face ? "selected" : ""}>${f}</option>`).join("")}</select></td>
      <td><input type="number" data-k="supplies" min="0" max="40" value="${p.supplies}"></td>
      <td><input type="number" data-k="intelligence" min="0" max="40" value="${p.intelligence}" ${p.human ? "disabled" : ""}></td>
      <td><input type="number" data-k="reproduction" min="0" max="60" value="${p.reproduction}"></td>
      <td><button type="button" class="ghost" data-wares="${i}">Wares${Object.keys(p.wares || {}).length || p.serfs ? " •" : ""}</button></td>`;
    tr.querySelectorAll("[data-k]").forEach((el) => el.addEventListener("change", () => {
      const k = el.dataset.k;
      if (el.type === "checkbox") p[k] = el.checked;
      else if (k === "hq_slot" || k === "face") p[k] = Number(el.value);
      else {
        const max = k === "reproduction" ? 60 : 40;
        p[k] = Math.max(0, Math.min(max, Math.trunc(Number(el.value) || 0)));
        el.value = p[k];
      }
      if (k === "human" && p.human && p.face) p.face = 0;
      if (k === "human" && !p.human && !p.face) p.face = i || 1;
      renderPlayers();
      update();
    }));
    tr.querySelector("[data-wares]").addEventListener("click", () => openWares(i));
    tb.appendChild(tr);
  });
}

// ---------------------------------------------------------------- conversion
function update() {
  clearTimeout(renderTimer);
  renderTimer = setTimeout(doUpdate, 60);
}

function doUpdate() {
  if (!state.s2) return;
  readUI();
  const ul = $("warnings");
  ul.innerHTML = "";
  for (const t of pendingNotes) addWarning(t);
  try {
    const res = run(state.s2, state.game, state.mapping);
    state.result = res;
    renderS1($("cv-s1"), res.save.map, res.save.map.cols > 256 ? 2 : 4);
    const [cols, rows] = [res.save.map.cols, res.save.map.rows];
    $("s1-caption").textContent = `Settlers 1 result · size ${res.conv.size} (${cols}×${rows}) · offset ${res.conv.offset.join(", ")}`;
    for (const w of res.warnings) addWarning(w);
    $("download").disabled = false;
  } catch (e) {
    state.result = null;
    addWarning(e.message, true);
    $("download").disabled = true;
  }
}

function addWarning(text, error = false) {
  const li = document.createElement("li");
  li.textContent = text;
  if (error) li.className = "error";
  $("warnings").appendChild(li);
}

// ---------------------------------------------------------------- wares dialog
function openWares(i) {
  const p = state.game.players[i];
  const setup = { index: i, human: p.human, supplies: p.supplies, wares: {}, serfs: p.serfs ?? null };
  const base = planCastle({ ...setup, serfs: p.serfs ?? null }, [0, 0], state.game.consume_tools ?? true);
  $("wares-title").textContent = `Player ${i + 1}: castle stock and serfs`;
  $("wares-hint").textContent = `Defaults come from supplies level ${p.supplies}, minus the emergency reserve ` +
    `(${base.reserve[0]} planks, ${base.reserve[1]} stone) and the tools the specialists take. Changed values are kept as overrides.`;
  const wg = $("ware-grid");
  wg.innerHTML = "";
  RESOURCES.forEach((name, j) => {
    const v = p.wares?.[name] ?? base.stock[j];
    wg.insertAdjacentHTML("beforeend", `<label class="${p.wares?.[name] !== undefined ? "changed" : ""}">${PRETTY(name)}<input type="number" min="0" max="65535" data-ware="${name}" data-base="${base.stock[j]}" value="${v}"></label>`);
  });
  const sg = $("serf-grid");
  sg.innerHTML = "";
  const cur = Object.fromEntries(p.serfs ?? DEFAULT_SERFS);
  SERF_TYPES.filter((n) => n !== "transporter" && n !== "transporter_inventory").forEach((name) => {
    sg.insertAdjacentHTML("beforeend", `<label>${PRETTY(name)}<input type="number" min="0" max="500" data-serf="${name}" value="${cur[name] ?? 0}"></label>`);
  });
  wg.querySelectorAll("input").forEach((el) => el.addEventListener("input", () =>
    el.parentElement.classList.toggle("changed", Number(el.value) !== Number(el.dataset.base))));
  $("wares-reset").onclick = () => {
    wg.querySelectorAll("input").forEach((el) => { el.value = el.dataset.base; el.parentElement.classList.remove("changed"); });
    const d = Object.fromEntries(DEFAULT_SERFS);
    sg.querySelectorAll("input").forEach((el) => { el.value = d[el.dataset.serf] ?? 0; });
  };
  const dlg = $("dlg-wares");
  dlg.onclose = () => {
    if (dlg.returnValue !== "ok") return;
    const wares = {};
    wg.querySelectorAll("input").forEach((el) => {
      const n = Math.max(0, Math.min(65535, Math.trunc(Number(el.value) || 0)));
      if (n !== Number(el.dataset.base)) wares[el.dataset.ware] = n;
    });
    const order = [...DEFAULT_SERFS.map(([n]) => n), ...SERF_TYPES.filter((n) => !DEFAULT_SERFS.some(([d]) => d === n))];
    const serfs = [];
    for (const name of order) {
      const el = sg.querySelector(`[data-serf="${name}"]`);
      const n = el ? Math.max(0, Math.trunc(Number(el.value) || 0)) : 0;
      if (n) serfs.push([name, n]);
    }
    p.wares = wares;
    p.serfs = JSON.stringify(serfs) === JSON.stringify(DEFAULT_SERFS) ? null : serfs;
    renderPlayers();
    update();
  };
  dlg.returnValue = "";
  dlg.showModal();
}

// ---------------------------------------------------------------- mapping dialog
function openMapping() {
  if (!state.s2) return;
  const s2 = state.s2;
  const work = clone(state.mapping);
  const counts = new Map();
  for (const blk of ["terrain1", "terrain2"]) for (const b of s2.blocks[blk]) counts.set(b & 0x3F, (counts.get(b & 0x3F) || 0) + 1);
  const hex = (n) => "0x" + n.toString(16).toUpperCase().padStart(2, "0");
  const tt = $("tab-terrain");
  tt.innerHTML = [...counts.entries()].sort((a, b) => a[0] - b[0]).map(([code, n]) => {
    const e = work.terrain?.[hex(code)] ?? { name: "unknown", s1: work.terrain_default ?? 5 };
    const opts = S1_TERRAINS.map(([v, l]) => `<option value="${v}" ${String(v) === String(e.s1) ? "selected" : ""}>${l}</option>`).join("");
    return `<div class="maprow"><span>${hex(code)} ${esc(e.name || "")} <small>${n} triangles</small></span><select data-terrain="${hex(code)}" data-name="${esc(e.name || "")}">${opts}</select></div>`;
  }).join("");

  const trees = new Map(), env = new Map();
  const typ = s2.blocks.obj_type, idx = s2.blocks.obj_index;
  for (let k = 0; k < typ.length; k++) {
    const t = typ[k], i = idx[k];
    if ((t === 0xC4 || t === 0xC5 || t === 0xC6) && (i & 0x30) === 0x30) {
      const sp = ((i >> 6) & 3) + (t === 0xC5 ? 4 : 0) + (t === 0xC6 ? 8 : 0);
      trees.set(sp, (trees.get(sp) || 0) + 1);
    } else if (t === 0xC8 || t === 0xC9) env.set(i, (env.get(i) || 0) + 1);
  }
  const kindSel = (attr, key, cur, name) => `<select ${attr}="${key}" data-name="${esc(name)}">${S1_KINDS.map((k) => `<option ${k === cur ? "selected" : ""}>${k}</option>`).join("")}</select>`;
  let html = "<h4>Trees</h4>";
  for (const [sp, n] of [...trees.entries()].sort((a, b) => a[0] - b[0])) {
    const e = work.trees?.[String(sp)] ?? { name: `tree ${sp}`, s1: "tree" };
    html += `<div class="maprow"><span>${esc(e.name)} <small>${n}</small></span>${kindSel("data-tree", sp, e.s1, e.name)}</div>`;
  }
  html += "<h4>Landscape objects</h4>";
  for (const [code, n] of [...env.entries()].sort((a, b) => a[0] - b[0])) {
    const e = work.environment?.[hex(code)] ?? { name: "decoration", s1: "none" };
    html += `<div class="maprow"><span>${hex(code)} ${esc(e.name)} <small>${n}</small></span>${kindSel("data-env", hex(code), e.s1, e.name)}</div>`;
  }
  if (!trees.size && !env.size) html += "<p class='hint'>No trees or landscape objects on this map.</p>";
  $("tab-objects").innerHTML = html;

  const h = work.height || {}, r = work.resources || {};
  const fields = [["height", "scale", "Height scale (auto = 1.25)", h.scale ?? "auto"],
    ["height", "offset", "Height offset", h.offset ?? 0],
    ["height", "max_slope", "Max slope (original S1 maps use 4)", h.max_slope ?? 4],
    ["resources", "amount_scale", "Mineral amount × (S2 amounts 1–7)", r.amount_scale ?? 4],
    ["resources", "fish_amount", "Fish per water vertex", r.fish_amount ?? 4]];
  $("tab-misc").innerHTML = fields.map(([sec, key, label, val]) =>
    `<div class="maprow"><span>${label}</span><input type="text" size="6" data-sec="${sec}" data-key="${key}" value="${esc(val)}"></div>`).join("") +
    `<label class="check"><input type="checkbox" id="beach" ${work.beach ? "checked" : ""}> Beach: grass next to water becomes sandy grass</label>`;

  document.querySelectorAll(".tab").forEach((b) => b.onclick = () => {
    document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === b));
    document.querySelectorAll(".tabpane").forEach((p) => { p.hidden = p.id !== b.dataset.tab; });
  });
  $("mapping-reset").onclick = () => { state.mapping = defaultMapping(); $("dlg-mapping").close("reset"); update(); };
  const dlg = $("dlg-mapping");
  dlg.onclose = () => {
    if (dlg.returnValue !== "ok") return;
    work.terrain = work.terrain || {};
    tt.querySelectorAll("[data-terrain]").forEach((el) => {
      work.terrain[el.dataset.terrain] = { name: el.dataset.name, s1: el.value === "water" ? "water" : Number(el.value) };
    });
    work.trees = work.trees || {};
    work.environment = work.environment || {};
    $("tab-objects").querySelectorAll("[data-tree]").forEach((el) => { work.trees[el.dataset.tree] = { name: el.dataset.name, s1: el.value }; });
    $("tab-objects").querySelectorAll("[data-env]").forEach((el) => { work.environment[el.dataset.env] = { name: el.dataset.name, s1: el.value }; });
    $("tab-misc").querySelectorAll("[data-sec]").forEach((el) => {
      const v = el.value.trim();
      work[el.dataset.sec] = work[el.dataset.sec] || {};
      work[el.dataset.sec][el.dataset.key] = v === "auto" ? "auto" : (Number.isFinite(Number(v)) && v !== "" ? Number(v) : v);
    });
    work.beach = $("beach").checked;
    state.mapping = work;
    update();
  };
  dlg.returnValue = "";
  dlg.showModal();
}

// ---------------------------------------------------------------- export
function download(name, bytes, type = "application/octet-stream") {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

function doDownload() {
  if (!state.result) return;
  const slot = Number($("slot").value);
  const name = slotName($("name").value.trim()) || "S2 MAP";
  download(`SAVE${slot}.DS`, state.result.bytes);
  setTimeout(() => download("ARCHIV.DS", archiveBytes(slot, name, state.archiv)), 400);
}

function exportPreset() {
  readUI();
  download("s2s1-preset.json", JSON.stringify({ game: state.game, mapping: state.mapping }, null, 2), "application/json");
}

async function importPreset(file) {
  try {
    const data = JSON.parse(await file.text());
    if (data.game) state.game = deepMerge(defaultGame(), data.game);
    if (data.mapping) state.mapping = data.mapping;
    else if (data.terrain) state.mapping = data;
    if (!data.game && !data.mapping && !data.terrain) state.game = deepMerge(defaultGame(), data);
    syncUI();
    update();
  } catch (e) {
    alert(`Could not read the preset: ${e.message}`);
  }
}

// ---------------------------------------------------------------- wiring
function init() {
  $("slot").innerHTML = Array.from({ length: 10 }, (_, i) => `<option value="${i}" ${i === 9 ? "selected" : ""}>slot ${i}</option>`).join("");
  $("file").addEventListener("change", (e) => loadFile(e.target.files[0]));
  const drop = $("drop");
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); loadFile(e.dataTransfer.files[0]); });
  for (const id of ["size", "placement", "ox", "oy", "padding", "padh", "castles", "tools"]) $(id).addEventListener("change", update);
  $("open-mapping").addEventListener("click", openMapping);
  $("download").addEventListener("click", doDownload);
  $("export-preset").addEventListener("click", exportPreset);
  $("import-preset").addEventListener("change", (e) => { if (e.target.files[0]) importPreset(e.target.files[0]); e.target.value = ""; });
  $("archiv").addEventListener("change", async (e) => {
    const f = e.target.files[0];
    state.archiv = f ? new Uint8Array(await f.arrayBuffer()) : null;
    if (state.archiv) {
      const opts = $("slot").options;
      for (let i = 0; i < 10; i++) {
        const used = state.archiv[i * 16 + 15] === 1;
        const n = used ? String.fromCharCode(...state.archiv.subarray(i * 16, i * 16 + 14)).trim() : "free";
        opts[i].textContent = `slot ${i} · ${n}`;
      }
    }
  });
  syncUI();
}

init();
