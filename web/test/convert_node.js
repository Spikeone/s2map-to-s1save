// Node CLI used by tests/test_converter.py to check JS == Python output.
// usage: node web/test/convert_node.js MAP.SWD game.json mapping.json out.DS
import fs from "fs";
import { S2Map } from "../js/swd.js";
import { run } from "../js/pipeline.js";

const [, , mapPath, gamePath, mappingPath, outPath] = process.argv;
const s2 = S2Map.parse(new Uint8Array(fs.readFileSync(mapPath)));
const game = JSON.parse(fs.readFileSync(gamePath, "utf8"));
const mapping = JSON.parse(fs.readFileSync(mappingPath, "utf8"));
const { bytes, warnings } = run(s2, game, mapping);
fs.writeFileSync(outPath, bytes);
console.log(JSON.stringify({ size: bytes.length, warnings }));
