// Lists every t("...") key in src/ that has no Bangla translation yet.
//   node scripts/i18n-check.mjs          → report
//   node scripts/i18n-check.mjs --strict → also exit 1 if any are missing (for CI)
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../src/", import.meta.url));
const files = [];
(function walk(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) walk(p);
    else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name)) files.push(p);
  }
})(root);

const used = new Map();
const call = /\bt\(\s*"((?:[^"\\]|\\.)*)"/g;
for (const file of files) {
  const text = readFileSync(file, "utf8");
  for (const m of text.matchAll(call)) {
    const key = m[1].replace(/\\"/g, '"');
    if (!used.has(key)) used.set(key, file.slice(root.length));
  }
}

const dict = readFileSync(join(root, "lib", "i18n.tsx"), "utf8") + readFileSync(join(root, "lib", "bn.ts"), "utf8");
const known = new Set();
for (const m of dict.matchAll(/^\s*(?:"((?:[^"\\]|\\.)*)"|([A-Za-z]\w*))\s*:/gm)) known.add((m[1] ?? m[2]).replace(/\\"/g, '"'));

const missing = [...used].filter(([k]) => !known.has(k));
for (const [key, file] of missing) console.log(`${file}: ${JSON.stringify(key)}`);
console.log(`\n${used.size} keys used, ${missing.length} without Bangla.`);
if (process.argv.includes("--strict") && missing.length) process.exit(1);
