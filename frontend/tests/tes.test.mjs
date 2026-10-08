import { readFileSync } from "node:fs";
import { strict as assert } from "node:assert";
import { test } from "node:test";
import ts from "typescript";
const source = readFileSync(new URL("../src/tesLogic.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } }).outputText;
const logic = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);
// Snapshot sellado real: la misma forma que devuelve /api/tes/analytics/latest.
const snapshot = JSON.parse(readFileSync(new URL("../../tests/fixtures/tes/snapshot.json", import.meta.url), "utf8"));
const summary = (patch = {}) => ({
  as_of: snapshot.as_of, data_date: snapshot.as_of, business_days_behind: 0, stale: false, build_id: snapshot.build_id,
  conventions_verified: true, publication: { reviewed: true }, latest_monitor: null, inbox_pending: 0, ...patch,
});

test("every snapshot metric lands in exactly one known group", () => {
  const groups = logic.groupMetrics(snapshot.metrics);
  assert.deepEqual(groups.map((group) => group.id), ["curva", "forwards", "inflacion", "real"]);
  assert.equal(groups.reduce((sum, group) => sum + group.items.length, 0), snapshot.metrics.length);
});

test("grouping tolerates null values and empty groups", () => {
  const metrics = snapshot.metrics.map((metric) => ({ ...metric, value: null, pctile_1y: null }));
  assert.equal(logic.groupMetrics(metrics).length, 4);
  assert.deepEqual(logic.groupMetrics([]), []);
});

test("attention: stale data offers tes-update and reports the inbox", () => {
  const items = logic.attentionItems(summary({ stale: true, business_days_behind: 7, inbox_pending: 2 }), snapshot, null);
  const stale = items.find((item) => item.key === "stale");
  assert.equal(stale.level, "critical");
  assert.equal(stale.job.id, "tes-update");
  assert.match(stale.hint, /2/);
});

test("attention: unverified conventions and unreviewed publication are flagged; clean state is empty", () => {
  const keys = logic.attentionItems(summary({ conventions_verified: false, publication: { reviewed: false } }), snapshot, null).map((item) => item.key);
  assert.deepEqual(keys, ["conventions", "review"]);
  assert.deepEqual(logic.attentionItems(summary(), snapshot, null), []);
  assert.deepEqual(logic.attentionItems(null, null, null), []);
});

test("attention: integrity problems come from /api/fixed-income/status", () => {
  const integrity = {
    sources: [{ source_id: "tes", label: "Banrep", status: "available", last_error: "timeout" }],
    series: [{ series: "tes_cop_1y", freshness: "age_alert", age_days: 9, continuity: { status: "ok", missing_count: 0 } }],
  };
  const keys = logic.attentionItems(summary(), snapshot, integrity).map((item) => item.key);
  assert.deepEqual(keys, ["src:tes", "age:tes_cop_1y"]);
});

test("range windows count back from the last observation and skip nulls", () => {
  assert.equal(logic.rangeCutoff("2026-09-25", "1A"), "2025-09-25");
  assert.equal(logic.rangeCutoff("2026-09-25", "5A"), "2021-09-25");
  assert.equal(logic.rangeCutoff("2026-09-25", "Máx"), "");
  const dates = ["2020-01-01", "2025-06-01", "2026-09-25"];
  const values = [1, null, 3];
  assert.deepEqual(logic.windowPoints(dates, values, "Máx"), [{ x: "2020-01-01", y: 1 }, { x: "2026-09-25", y: 3 }]);
  assert.deepEqual(logic.windowPoints(dates, values, "1A"), [{ x: "2026-09-25", y: 3 }]);
  assert.deepEqual(logic.windowPoints([], undefined, "1A"), []);
});

test("bond form becomes query parameters without doing bond math", () => {
  assert.deepEqual(logic.bondParams({ coupon: "7,5", years: "10", frequency: 2, mode: "yield", value: "11.2" }),
    { coupon: 7.5, maturity_years: 10, frequency: 2, yield: 11.2 });
  assert.deepEqual(logic.bondParams({ coupon: "7", years: "3", frequency: 1, mode: "price", value: "98" }),
    { coupon: 7, maturity_years: 3, frequency: 1, price: 98 });
  assert.equal(logic.bondParams({ coupon: "", years: "3", frequency: 1, mode: "yield", value: "5" }), null);
  assert.equal(logic.bondParams({ coupon: "7", years: "0", frequency: 1, mode: "yield", value: "5" }), null);
  assert.equal(logic.bondParams({ coupon: "7", years: "3", frequency: 1, mode: "price", value: "0" }), null);
  assert.equal(logic.parseDecimal("abc"), null);
});

test("curve price accepts a number or a price object", () => {
  assert.deepEqual(logic.curvePrice(101.5), { clean: 101.5, dirty: null });
  assert.deepEqual(logic.curvePrice({ dirty: 102, clean: 101 }), { clean: 101, dirty: 102 });
  assert.deepEqual(logic.curvePrice(null), { clean: null, dirty: null });
});

test("event kinds are readable and unknown ones degrade", () => {
  assert.equal(logic.eventKind("policy_decision"), "Decisión de tasa");
  assert.equal(logic.eventKind("other_kind"), "other kind");
});
