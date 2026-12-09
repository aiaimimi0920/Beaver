import assert from "node:assert/strict";
import test from "node:test";
import { DeliveryFileReads } from "../src/ui/asset-task/delivery-file-reads";

function openReads() {
  const reads = new DeliveryFileReads();
  reads.open();
  return reads;
}

test("only the newest preview is current while independently clicked files can both finish", () => {
  const reads = openReads();
  const olderPreview = reads.preview();
  const first = reads.download("first.txt");
  const latestPreview = reads.preview();
  const second = reads.download("second.txt");
  assert.ok(first && second);
  assert.equal(olderPreview(), false);
  assert.ok(latestPreview());
  assert.ok(second.current() && second.finish());
  assert.ok(first.current() && first.finish());
  assert.ok(latestPreview());
  assert.deepEqual(reads.pendingPaths, []);
});

test("duplicate paths are suppressed, independent reads are bounded, and failed tickets release their slot", () => {
  const reads = openReads();
  const first = reads.download("folder/a.txt");
  assert.ok(first);
  assert.equal(reads.download("folder/a.txt"), undefined);
  const second = reads.download("another/a.txt");
  assert.ok(second);
  assert.equal(reads.download("third.txt"), undefined);
  assert.deepEqual(reads.pendingPaths, ["folder/a.txt", "another/a.txt"]);
  assert.ok(first.finish());
  const retry = reads.download("folder/a.txt");
  assert.ok(retry);
  assert.equal(first.finish(), false);
  assert.ok(retry.current() && second.current());
  assert.ok(second.finish());
  assert.ok(reads.download("third.txt")?.current());
});

test("closing makes stale results inert and an identically named retry is not affected", () => {
  const reads = openReads();
  const preview = reads.preview();
  const first = reads.download("same.txt");
  assert.ok(first);
  reads.close();
  assert.equal(reads.active, false);
  assert.equal(preview(), false);
  assert.equal(reads.download("same.txt"), undefined);
  assert.deepEqual(reads.pendingPaths, []);
  reads.open();
  const next = reads.download("same.txt");
  assert.ok(next);
  assert.equal(first.current(), false);
  assert.equal(first.finish(), false);
  assert.ok(next.current());
});
