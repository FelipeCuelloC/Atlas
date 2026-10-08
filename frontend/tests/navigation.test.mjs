import { readFileSync } from "node:fs";
import { strict as assert } from "node:assert";
import { test } from "node:test";
import ts from "typescript";
const load = async (file) => {
  const source = readFileSync(new URL(`../src/${file}`, import.meta.url), "utf8");
  const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } }).outputText;
  return import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);
};
const { PAGES, readRoute, resolvePage, resolveShortcut } = await load("navigation.ts");
const { visiblePageIds } = await load("projectFocus.ts");
const frozenVisible = visiblePageIds(true);
const openVisible = visiblePageIds(false);

test("TES pages own shortcuts 1-9 in order", () => {
  const ids = ["monitor", "curva", "bono", "inflacion", "eventos", "catalogo", "publicar", "jobs", "library"];
  ids.forEach((id, index) => {
    assert.equal(PAGES.find((page) => page.shortcut === String(index + 1)).id, id);
    assert.equal(readRoute(`#/${id}`).page, id);
  });
  assert.equal(PAGES.find((page) => page.id === "postmaker"), undefined);
  assert.equal(readRoute("#/postmaker").page, "monitor");
});
test("legacy pages have no shortcut", () => {
  for (const id of ["company", "quant", "lab", "phase4", "world", "economic-brain"]) assert.equal(PAGES.find((page) => page.id === id).shortcut, "");
  assert.equal(new Set(PAGES.map((page) => page.shortcut).filter(Boolean)).size, 9);
});
test("while frozen, aliases and shortcuts resolve only among visible pages", () => {
  for (const alias of ["emp", "empresa", "lab", "laboratorio", "mundo", "world", "brain", "economia", "qnt", "quant", "f4", "fase4", "paper"]) {
    assert.equal(resolvePage(alias, frozenVisible), undefined, alias);
  }
  assert.equal(resolvePage("linkedin", frozenVisible).id, "publicar");
  assert.equal(resolvePage("Inflación", frozenVisible).id, "inflacion");
  assert.equal(resolvePage("5", frozenVisible).id, "eventos");
  assert.equal(resolvePage("trab", frozenVisible).id, "jobs");
  assert.equal(resolvePage("", frozenVisible), undefined);
  assert.equal(resolveShortcut("7", frozenVisible).id, "publicar");
  assert.equal(resolveShortcut("0", frozenVisible), undefined);
  assert.equal(resolveShortcut("", frozenVisible), undefined);
});
test("when unfrozen the legacy aliases come back, still without shortcuts", () => {
  assert.equal(resolvePage("emp", openVisible).id, "company");
  assert.equal(resolvePage("f4", openVisible).id, "phase4");
  assert.equal(resolveShortcut("2", openVisible).id, "curva");
});
test("catalogue and company routes", () => {
  assert.equal(readRoute("#/company/aapl").ticker, "AAPL");
  const route = readRoute("#/catalogo/monitor-semanal/abc123");
  assert.equal(route.product, "monitor-semanal");
  assert.equal(route.instance, "abc123");
  assert.equal(readRoute("#/catalogo/../x").product, undefined);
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
