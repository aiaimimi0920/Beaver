import assert from "node:assert/strict";
import test from "node:test";
import type { Task } from "../src/shared/types";
import {
  matchesTaskRollback,
  prepareTaskRollback,
} from "../src/ui/task-rollback-intent";

function changes() {
  return {
    id: "verified-task",
    projectId: "project",
    status: "completed" as Task["status"],
    changes: [
      { path: "docs/keep.txt", before: "a", after: "b" },
      { path: "docs/new.txt", after: "c" },
      { path: "docs/deleted.txt", before: "d" },
    ],
  };
}

test("preparing review takes exact immutable file changes and keep identity", () => {
  const task = changes();
  const keep = ["docs/keep.txt", "docs/deleted.txt"];
  const review = prepareTaskRollback(task, keep)!;
  assert.deepEqual(review.keep, keep);
  assert.notEqual(review.keep, keep);
  assert.equal(
    matchesTaskRollback(
      review,
      {
        ...task,
        changes: [...task.changes].reverse(),
      },
      [...keep].reverse(),
    ),
    true,
  );
  assert.equal(
    matchesTaskRollback(review, { ...task, projectId: "other" }, keep),
    false,
  );
  assert.equal(
    matchesTaskRollback(review, { ...task, id: "other" }, keep),
    false,
  );
  assert.equal(
    matchesTaskRollback(review, { ...task, status: "rolledBack" }, keep),
    false,
  );
  assert.equal(matchesTaskRollback(review, task, ["docs/new.txt"]), false);

  task.changes[0]!.before = "different";
  assert.equal(matchesTaskRollback(review, task, keep), false);
  assert.deepEqual(review.changes.get("docs/keep.txt"), ["a", "b"]);
  keep.push("docs/new.txt");
  assert.deepEqual(review.keep, ["docs/keep.txt", "docs/deleted.txt"]);
});

test("new paths, replaced output, duplicate changes or removed kept files need new explicit review", () => {
  const task = changes();
  const keep = ["docs/keep.txt"];
  const review = prepareTaskRollback(task, keep)!;
  assert.equal(
    matchesTaskRollback(
      review,
      { ...task, changes: [...task.changes, { path: "newer", after: "e" }] },
      keep,
    ),
    false,
  );
  assert.equal(
    matchesTaskRollback(
      review,
      {
        ...task,
        changes: task.changes.map((c) =>
          c.path === "docs/new.txt" ? { ...c, after: "changed" } : c,
        ),
      },
      keep,
    ),
    false,
  );
  assert.equal(
    matchesTaskRollback(
      review,
      {
        ...task,
        changes: [task.changes[0]!, task.changes[0]!, task.changes[2]!],
      },
      keep,
    ),
    false,
  );
  const missing = { ...task, changes: task.changes.slice(1) };
  assert.equal(prepareTaskRollback(missing, keep), undefined);
  assert.ok(prepareTaskRollback(missing, []));
  assert.equal(prepareTaskRollback(task, [...keep, ...keep]), undefined);
});
