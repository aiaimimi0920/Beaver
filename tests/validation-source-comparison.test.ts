import assert from "node:assert/strict";
import test from "node:test";
import {
  exactSourceReceipt,
  visibleSourceComparison,
} from "../src/ui/validation/SourcePanel";

const path = "scripts/hud.gd";
const snapshotId = "frozen-baseline";
const receipt = {
  path,
  snapshotId,
  sha256: "a".repeat(64),
  historical: "extends Node2D",
  current: "extends Node2D",
};
const scope = JSON.stringify(["project", "run", snapshotId, path]);
const { current, ...historical } = receipt;
const remembered = { scope, source: historical };

test("a source receipt must match the exact normalized file and snapshot", () => {
  assert.deepEqual(
    exactSourceReceipt("res://" + path, snapshotId, receipt),
    receipt,
  );
  assert.equal(
    exactSourceReceipt(path, snapshotId, { ...receipt, current: null }).current,
    null,
  );
  for (const value of [
    { ...receipt, path: "another.gd" },
    { ...receipt, snapshotId: "another-snapshot" },
    { ...receipt, sha256: "invalid" },
    { ...receipt, current: 0 },
  ])
    assert.throws(() => exactSourceReceipt(path, snapshotId, value));
});

test("pending, failed and out-of-scope refreshes hide the previous current code", () => {
  const last = { request: 1, scope, source: receipt };
  const reading = visibleSourceComparison(2, scope, last, remembered);
  assert.equal(reading.pending, true);
  assert.equal(reading.current, undefined);
  assert.deepEqual(reading.historical, historical);
  const failure = { request: 2, scope, problem: "Historical source changed" };
  const failed = visibleSourceComparison(2, scope, failure, remembered);
  assert.equal(failed.pending, false);
  assert.equal(failed.current, undefined);
  assert.equal(failed.problem, failure.problem);
  assert.deepEqual(failed.historical, historical);
  assert.equal(
    visibleSourceComparison(3, "other", failure, remembered).historical,
    undefined,
  );
  assert.equal(
    visibleSourceComparison(1, "other", last, remembered).current,
    undefined,
  );
  const updated = { ...receipt, current: "extends Node2D\n# edited" };
  const recovered = visibleSourceComparison(
    3,
    scope,
    { request: 3, scope, source: updated },
    remembered,
  );
  assert.equal(recovered.problem, undefined);
  assert.equal(recovered.current?.current, updated.current);
});
