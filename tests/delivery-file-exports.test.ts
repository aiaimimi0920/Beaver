import assert from "node:assert/strict";
import test from "node:test";
import type { Run } from "../src/ui/api";
import {
  DeliveryFileExports,
  deliveryExportsFor,
  verifiedExportPath,
} from "../src/ui/asset-task/delivery-file-exports";

const first = { projectId: "p", taskId: "task", candidateId: "a" };

test("the same exact pending export is suppressed, while different candidates and projects remain independent", () => {
  const exports = new DeliveryFileExports();
  const other = { ...first, candidateId: "b" };
  const foreign = { ...first, projectId: "another" };
  const origin = exports.begin(first)!;
  assert.deepEqual(exports.snapshot(first), { phase: "pending" });
  assert.equal(exports.begin({ ...first }), undefined);
  assert.equal(exports.begin({ ...first, projectId: "" }), undefined);
  const sibling = exports.begin(other)!;
  assert.equal(exports.snapshot(foreign), undefined);
  const foreignExport = exports.begin(foreign)!;
  sibling.success("C:\\candidate-b");
  origin.success("C:\\candidate-a");
  foreignExport.success("C:\\candidate-foreign");
  assert.deepEqual(exports.snapshot(first), {
    phase: "done",
    path: "C:\\candidate-a",
  });
  assert.deepEqual(exports.snapshot(other), {
    phase: "done",
    path: "C:\\candidate-b",
  });
  assert.deepEqual(exports.snapshot(foreign), {
    phase: "done",
    path: "C:\\candidate-foreign",
  });
});

test("an explicitly repeated export can finish without being overwritten by stale settlement", () => {
  const exports = new DeliveryFileExports();
  let events = 0;
  const unsubscribe = exports.subscribe(() => events++);
  const prior = exports.begin(first)!;
  prior.success("/complete");
  const next = exports.begin(first)!;
  prior.failure("stale request finished");
  assert.deepEqual(exports.snapshot(first), { phase: "pending" });
  next.failure("transport unconfirmed");
  next.success("/not-a-confirmed-receipt");
  assert.deepEqual(exports.snapshot(first), {
    phase: "error",
    detail: "transport unconfirmed",
  });
  assert.equal(events, 4);
  unsubscribe();
  const manual = exports.begin(first)!;
  manual.success("/another-verified-export");
  assert.equal(events, 4);
});

test("completed history is bounded without evicting active tickets or crossing window owners", () => {
  const owner: Run = async () => {};
  const other: Run = async () => {};
  const exports = deliveryExportsFor(owner);
  const active = exports.begin(first)!;
  const rows = Array.from({ length: 18 }, (_, i) => ({
    ...first,
    candidateId: `settled-${i}`,
  }));
  for (const [index, row] of rows.entries())
    exports.begin(row)!.success(`/candidate-${index}`);
  assert.deepEqual(exports.snapshot(first), { phase: "pending" });
  assert.strictEqual(deliveryExportsFor(owner), exports);
  assert.equal(deliveryExportsFor(other).snapshot(first), undefined);
  assert.equal(exports.snapshot(rows[0]!), undefined);
  assert.equal(exports.snapshot(rows[1]!), undefined);
  assert.deepEqual(exports.snapshot(rows[2]!), {
    phase: "done",
    path: "/candidate-2",
  });
  active.success("/owned-result");
  assert.deepEqual(exports.snapshot(first), {
    phase: "done",
    path: "/owned-result",
  });
});

test("display the native export path unchanged and fail closed for malformed success", () => {
  const path = "\\\\?\\D:\\部件\\ candidate-a ";
  assert.equal(verifiedExportPath({ path }), path);
  for (const value of [
    null,
    {},
    { path: 1 },
    { path: "" },
    { path: " " },
    { path: "bad\0path" },
  ])
    assert.throws(() => verifiedExportPath(value), /未获得有效的导出路径/);
});
