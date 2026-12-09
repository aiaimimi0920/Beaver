import assert from "node:assert/strict";
import test from "node:test";
import {
  FeatureAddSession,
  matchesFeatureAdd,
} from "../src/ui/feature-add-session";

const dialogue = { id: "dialogue", version: "1.0.0" };
const inventory = { id: "inventory", version: "2.0.0" };

test("only the same project and package share the in-flight gate across view visits", () => {
  const session = new FeatureAddSession();
  const idleA = session.snapshot("project-a");
  const idleB = session.snapshot("project-b");
  let updates = 0;
  const stop = session.subscribe(() => updates++);
  const a = session.begin("project-a", dialogue);
  assert.ok(a);
  const activeA = session.snapshot("project-a");
  assert.notEqual(activeA, idleA);
  assert.equal(activeA.get(dialogue.id), a);
  assert.equal(session.snapshot("project-b"), idleB);
  assert.equal(session.begin("project-a", dialogue), undefined);
  assert.equal(
    session.begin("project-a", { ...dialogue, version: "2.0.0" }),
    undefined,
  );
  assert.equal(session.snapshot("project-a"), activeA);
  assert.equal(updates, 1);

  const sibling = session.begin("project-a", inventory);
  const b = session.begin("project-b", dialogue);
  assert.ok(sibling && b);
  session.finish(a);
  assert.equal(session.snapshot("project-a").get(inventory.id), sibling);
  assert.equal(session.snapshot("project-b").get(dialogue.id), b);
  stop();
  session.finish(b);
  assert.equal(session.snapshot("project-b"), idleB);
  assert.equal(updates, 4);
});

test("a completed or failed request releases only its exact intent, permitting a deliberate repeat", () => {
  const session = new FeatureAddSession();
  const first = session.begin("project-a", dialogue);
  assert.ok(first);
  session.finish(first);
  const later = session.begin("project-a", dialogue);
  assert.ok(later);
  assert.notEqual(first, later);
  session.finish(first);
  assert.equal(session.snapshot("project-a").get(dialogue.id), later);
  session.finish(later);
  assert.equal(session.snapshot("project-a").size, 0);
});

test("the acknowledgment must identify the actual task and exact package/project submitted", () => {
  const session = new FeatureAddSession();
  const intent = session.begin("project-a", dialogue);
  assert.ok(intent);
  const receipt = {
    id: "synthetic-queued-task",
    projectId: "project-a",
    feature: { ...dialogue, snapshot: {} },
    status: "queued",
  };
  assert.equal(matchesFeatureAdd(intent, receipt), true);
  for (const invalid of [
    undefined,
    { ...receipt, id: " " },
    { ...receipt, projectId: "project-b" },
    { ...receipt, feature: inventory },
    { ...receipt, feature: { ...dialogue, version: "2.0.0" } },
    { ...receipt, feature: { id: "dialogue" } },
  ]) {
    assert.equal(matchesFeatureAdd(intent, invalid), false);
  }
});
