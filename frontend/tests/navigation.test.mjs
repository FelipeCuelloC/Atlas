import { readFileSync } from "node:fs";
import { strict as assert } from "node:assert";
import { test } from "node:test";
import ts from "typescript";
const source = readFileSync(new URL("../src/navigation.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } }).outputText;
const { PAGES, readRoute } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);
test("existing routes and shortcuts survive visual regrouping", () => {
  const ids = ["monitor", "company", "quant", "lab", "phase4", "world", "jobs"];
  ids.forEach((id, index) => {
    assert.equal(PAGES.find((page) => page.shortcut === String(index+1)).id, id);
    assert.equal(readRoute(`#/${id}`).page, id);
  });
  assert.equal(readRoute("#/company/aapl").ticker, "AAPL");
});
test("PDF page links preserve the exact version", () => {
  const hash = "a".repeat(64);
  const route = readRoute(`#/library/markowitz-1952/${hash}/3`);
  assert.equal(route.versionHash, hash);
  assert.equal(route.pdfPage, 3);
  assert.equal(readRoute(`#/library/markowitz-1952/${hash}/0`).pdfPage, 1);
});
test("malformed hash and unknown page fail safely", () => {
  assert.equal(readRoute("#/library/%E0%A4%A/../3").paperId, undefined);
  assert.equal(readRoute("#/other").page, "monitor");
  assert.equal(readRoute("#/library?module=quant").moduleFilter, "quant");
});
