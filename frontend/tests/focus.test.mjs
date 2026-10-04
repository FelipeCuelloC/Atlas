import { readFileSync } from "node:fs";
import { strict as assert } from "node:assert";
import { test } from "node:test";
import ts from "typescript";
const source = readFileSync(new URL("../src/projectFocus.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } }).outputText;
const { visiblePageIds, frozenPage } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);
test("freeze hides research but keeps knowledge and publication preparation", () => {
  assert.deepEqual(visiblePageIds(true), ["monitor", "library", "postmaker", "jobs"]);
  for (const page of ["company", "lab", "world", "economic-brain"]) assert.equal(frozenPage(page,true),true);
  assert.equal(frozenPage("library",true),false);
});
test("legacy routes stay available when freeze is explicitly disabled", () => {
  assert.equal(frozenPage("company",false),false);
  assert.ok(visiblePageIds(false).includes("quant"));
});
