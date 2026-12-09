import assert from "node:assert/strict";
import test from "node:test";
import {
  objectTaskRevisionImpact,
  requireObjectTaskRevisionEligibility,
  validateObjectTaskRevisionPlan,
} from "../src/shared/object-task-revision-plan";
import { objectTaskDefinition } from "../src/shared/object-task-revisions";
import { parseObjectTaskSnapshot } from "../src/shared/object-task-snapshot";
import { objectTaskSnapshot } from "./fixtures/object-tasks";

function fixture() {
  const snapshot = objectTaskSnapshot();
  return {
    snapshot,
    coarse: snapshot.tasks.find((t) => t.id === "coarse")!,
    medium: snapshot.tasks.find((t) => t.id === "medium")!,
    independent: snapshot.tasks.find((t) => t.id === "independent")!,
    fine: snapshot.tasks.find((t) => t.id === "fine")!,
  };
}

test("impact traverses mixed owned/dependent edges through a cancelled intermediate, without duplicates", () => {
  const { snapshot, coarse, medium, independent, fine } = fixture();
  medium.status = "cancelled";
  snapshot.runs.find((run) => run.id === medium.runId)!.status = "cancelled";
  fine.dependsOn = [coarse.id, independent.id, coarse.id];
  independent.dependsOn = [fine.id]; // Cycle may exist in a viewed history; scope still terminates.
  assert.deepEqual(objectTaskRevisionImpact(snapshot, coarse.id), [
    "coarse",
    "fine",
    "independent",
  ]);
  assert.deepEqual(objectTaskRevisionImpact(snapshot, fine.id), [
    "fine",
    "independent",
  ]);
  assert.throws(
    () => parseObjectTaskSnapshot(snapshot, coarse.projectId),
    /依赖重复/,
  );
  assert.throws(
    () => requireObjectTaskRevisionEligibility(snapshot, coarse.id),
    /迭代已开始、已撤销/,
  );
});

test("only responsibility edges constrain eligibility; dependents still appear in the impact list", () => {
  const { snapshot, coarse, independent } = fixture();
  independent.dependsOn = [coarse.id];
  independent.status = "running";
  snapshot.runs.find((run) => run.id === independent.runId)!.status = "running";
  assert.equal(
    requireObjectTaskRevisionEligibility(snapshot, coarse.id),
    coarse,
  );
  assert.deepEqual(objectTaskRevisionImpact(snapshot, coarse.id), [
    "coarse",
    "fine",
    "independent",
    "medium",
  ]);
  assert.throws(
    () =>
      validateObjectTaskRevisionPlan(snapshot, coarse.id, {
        ...objectTaskDefinition(coarse),
        dependsOn: [independent.id],
      }),
    /依赖存在环路/,
  );
});

test("invalid dangling/duplicate receipts are not legitimized by the local impact projection", () => {
  const { snapshot, coarse, fine } = fixture();
  fine.dependsOn = ["removed-historical-node"];
  assert.deepEqual(
    objectTaskRevisionImpact(snapshot, "removed-historical-node"),
    ["fine"],
  );
  assert.throws(
    () => parseObjectTaskSnapshot(snapshot, coarse.projectId),
    /缺失/,
  );
  fine.dependsOn = [];
  snapshot.tasks.push({ ...coarse });
  assert.throws(
    () => parseObjectTaskSnapshot(snapshot, coarse.projectId),
    /重复 ID/,
  );
});

test("a long plan projection inspects the snapshot only once to index, then once to report", () => {
  const { snapshot, coarse } = fixture();
  const ordered = Array.from({ length: 300 }, (_, i) => {
    const key = (n: number) => "task-" + String(n).padStart(3, "0");
    return {
      ...coarse,
      id: key(i),
      dependsOn: i ? [key(i - 1)] : [],
      status: i === 101 ? ("cancelled" as const) : ("planned" as const),
    };
  });
  let reads = 0;
  snapshot.tasks = new Proxy(ordered, {
    get(source, property, receiver) {
      if (typeof property === "string" && /^\d+$/.test(property)) reads++;
      return Reflect.get(source, property, receiver);
    },
  });
  const impacted = objectTaskRevisionImpact(snapshot, "task-000");
  assert.equal(impacted.length, 299);
  assert.equal(impacted.at(-1), "task-299");
  assert.ok(!impacted.includes("task-101"));
  assert.equal(reads, 600);
});
