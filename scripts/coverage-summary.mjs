// Prints the backend and frontend line coverage side by side.
// Reads coverage.xml (pytest-cov) and frontend/coverage/lcov.info (node --test), no dependency.
import { readFileSync } from "node:fs";

function backend() {
  const xml = readFileSync("coverage.xml", "utf8");
  return {
    found: Number(xml.match(/lines-valid="(\d+)"/)[1]),
    hit: Number(xml.match(/lines-covered="(\d+)"/)[1]),
  };
}

function frontend() {
  const sum = (tag) =>
    [...readFileSync("frontend/coverage/lcov.info", "utf8").matchAll(new RegExp(`^${tag}:(\\d+)`, "gm"))]
      .reduce((total, m) => total + Number(m[1]), 0);
  return { found: sum("LF"), hit: sum("LH") };
}

const columns = [
  ["Backend", backend()],
  ["Frontend", frontend()],
].map(([name, { found, hit }]) => [
  name,
  `${found ? ((100 * hit) / found).toFixed(1) : "0.0"}%`,
  `${hit}/${found} lines`,
]);

// One column per side, one row per line of text.
const widths = columns.map((c) => Math.max(...c.map((cell) => cell.length)));
const row = (i) => `│ ${columns.map((c, j) => c[i].padEnd(widths[j])).join(" │ ")} │`;
const rule = (l, m, r) => `${l}${widths.map((w) => "─".repeat(w + 2)).join(m)}${r}`;

console.log("\nCoverage summary");
console.log(rule("┌", "┬", "┐"));
console.log([row(0), rule("├", "┼", "┤"), row(1), row(2)].join("\n"));
console.log(rule("└", "┴", "┘"));
