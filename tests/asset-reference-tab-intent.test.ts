import assert from "node:assert/strict";
import test from "node:test";
import { assetReferenceTabVisits } from "../src/ui/asset-task/asset-reference-tab-intent";

test("a frozen reference may open the editor only in the original tab visit", () => {
  const tabs = assetReferenceTabVisits();
  const capture = tabs.capture();
  assert.equal(tabs.capture(), capture);
  assert.equal(tabs.matches(capture), true);

  // A deliberate visit to another tab and back is not the original visit.
  tabs.navigated();
  assert.equal(tabs.matches(capture), false);
  tabs.navigated();
  assert.equal(tabs.matches(capture), false);
  assert.equal(tabs.matches(tabs.capture()), true);
});

test("another asset window never reuses a previous window's visit", () => {
  const first = assetReferenceTabVisits();
  const second = assetReferenceTabVisits();
  assert.equal(second.matches(first.capture()), false);
  assert.equal(second.matches(second.capture()), true);
});
