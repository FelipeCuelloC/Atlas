import { readFileSync } from "node:fs";
import { strict as assert } from "node:assert";
import { test } from "node:test";
import ts from "typescript";
const source = readFileSync(new URL("../src/projectFocus.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } }).outputText;
const { visiblePageIds, frozenPage } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);
test("freeze shows only the TES pages, knowledge and jobs", () => {
  assert.deepEqual(visiblePageIds(true), ["monitor", "curva", "bono", "inflacion", "eventos", "catalogo", "publicar", "jobs", "library"]);
  for (const page of ["company", "lab", "world", "economic-brain"]) assert.equal(frozenPage(page, true), true);
  assert.equal(frozenPage("library", true), false);
});
test("quant and phase4 are hidden but keep their read-only historical routes while frozen", () => {
  for (const page of ["quant", "phase4"]) {
    assert.equal(visiblePageIds(true).includes(page), false);
    assert.equal(frozenPage(page, true), false);
  }
});
test("legacy routes stay available when freeze is explicitly disabled", () => {
  assert.equal(frozenPage("company", false), false);
  assert.ok(visiblePageIds(false).includes("quant"));
  assert.ok(visiblePageIds(false).includes("curva"));
});
