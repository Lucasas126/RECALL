// Data files are told apart by extension and shown with a badge; runs the real helpers from app.js.
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = src.indexOf("// ---- data files");
const end = src.indexOf("// ---- end data files");
assert(start > 0 && end > start, "data files block not found in app.js");
const { isDataFile, DATA_EXTENSIONS, MAX_DATA_FILE_BYTES } = new Function(
  src.slice(start, end) + "; return { isDataFile, DATA_EXTENSIONS, MAX_DATA_FILE_BYTES };")();

for (const name of ["a.csv", "A.TSV", "x.json", "x.jsonl", "x.ndjson", "x.xlsx", "x.parquet", "x.txt", "x.zip", "x.yaml", "x.yml", "x.xml", "x.log"]) {
  assert.strictEqual(isDataFile({ name, type: "" }), true, name);
}
for (const name of ["a.pdf", "a.png", "csv", "a.csv.exe", "", undefined]) assert.strictEqual(isDataFile({ name }), false, String(name));
assert.strictEqual(MAX_DATA_FILE_BYTES, 100 * 1024 * 1024);
assert.strictEqual(DATA_EXTENSIONS.length, 13);

// the file input offers the same extensions
const html = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "index.html"), "utf8");
const accept = /id="file-input"[^>]*accept="([^"]*)"/.exec(html)[1].split(",");
for (const ext of DATA_EXTENSIONS) assert(accept.includes("." + ext), ext);
console.log("ok");
