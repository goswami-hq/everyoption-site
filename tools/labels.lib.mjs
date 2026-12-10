// Reads content/insurance/labels.toml, the one place for the insurance status words (his words, ai-hq HQ chat 2026-12-09).
// The file is flat ([status.<key>] tables of key = "string" lines), so a small reader is enough; it throws on anything else.
import { readFileSync } from "node:fs";

export function statusLabels() {
  const out = {};
  let cur = null;
  for (const raw of readFileSync(new URL("../content/insurance/labels.toml", import.meta.url), "utf8").split("\n")) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    let m = line.match(/^\[status\.([a-z_]+)\]$/);
    if (m) { cur = out[m[1]] = {}; continue; }
    m = line.match(/^([a-z_]+) = "((?:[^"\\]|\\.)*)"$/);
    if (!m || !cur) throw new Error(`labels.toml: cannot read line: ${raw}`);
    cur[m[1]] = JSON.parse(`"${m[2]}"`);
  }
  return out;
}
