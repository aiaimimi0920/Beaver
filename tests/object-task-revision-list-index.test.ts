import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  editableObjectTaskIds,
  requireObjectTaskRevisionEligibility,
} from "../src/shared/object-task-revision-plan";
import type { ObjectTaskSnapshot } from "../src/shared/object-tasks";
import { ObjectTaskList } from "../src/ui/object-tasks/ObjectTaskList";
import { objectTaskSnapshot } from "./fixtures/object-tasks";

function indexes(snapshot: ObjectTaskSnapshot) {
  return [
    new Map(snapshot.tasks.map((task) => [task.id, task])),
    new Map(snapshot.runs.map((run) => [run.id, run])),
  ] as const;
}

function expectEditable(snapshot: ObjectTaskSnapshot, ids: string[]) {
  const editable = editableObjectTaskIds(...indexes(snapshot));
  assert.deepEqual([...editable].sort(), ids.sort());
  for (const task of snapshot.tasks) {
    if (editable.has(task.id))
      assert.equal(
        requireObjectTaskRevisionEligibility(snapshot, task.id),
        task,
      );
    else
      assert.throws(() =>
        requireObjectTaskRevisionEligibility(snapshot, task.id),
      );
  }
}

test("run baselines and active ownership block only the affected revision targets", () => {
  const snapshot = objectTaskSnapshot();
  const [tasks, runs] = indexes(snapshot);
  expectEditable(snapshot, ["coarse", "medium", "fine", "independent"]);
  tasks.get("independent")!.status = "running";
  runs.get("run-independent")!.status = "running";
  // 'fine' depends on 'independent' but does not own it.
  expectEditable(snapshot, ["coarse", "medium", "fine"]);
  tasks.get("fine")!.status = "failed";
  expectEditable(snapshot, []);
  assert.throws(
    () => requireObjectTaskRevisionEligibility(snapshot, "coarse"),
    /责任范围中已有任务开始执行/,
  );
  tasks.get("fine")!.status = "planned";
  runs.get("run-hero")!.baselineVersionId = "already-frozen";
  expectEditable(snapshot, []);
  assert.throws(
    () => requireObjectTaskRevisionEligibility(snapshot, "fine"),
    /已有执行基准/,
  );
});

test("cancelled children and immediate parent restrictions keep their distinct meaning", () => {
  const snapshot = objectTaskSnapshot();
  const [tasks, runs] = indexes(snapshot);
  tasks.get("coarse")!.status = "cancelled";
  expectEditable(snapshot, ["fine", "independent"]);
  assert.throws(
    () => requireObjectTaskRevisionEligibility(snapshot, "medium"),
    /责任父任务已撤销/,
  );
  tasks.get("coarse")!.status = "planned";
  tasks.get("medium")!.status = "cancelled";
  runs.get("run-hero")!.status = "cancelled";
  expectEditable(snapshot, ["independent"]);
  tasks.get("fine")!.status = "cancelled";
  expectEditable(snapshot, ["coarse", "independent"]);
});

test("list labels re-evaluate live states at an unchanged plan revision and fail closed on duplicate indexes", () => {
  const snapshot = objectTaskSnapshot();
  const render = () =>
    renderToStaticMarkup(
      createElement(ObjectTaskList, { snapshot, onRevise: () => {} }),
    );
  const [tasks, runs] = indexes(snapshot);
  assert.match(render(), /aria-label="修订任务 Game 的定义"/);
  tasks.get("medium")!.status = "running";
  runs.get("run-hero")!.status = "running";
  assert.match(render(), /aria-label="查看任务 Game 的修订历史"/);
  assert.match(render(), /aria-label="修订任务 Independent iteration 的定义"/);
  expectEditable(snapshot, ["independent"]);

  snapshot.runs.push({ ...runs.get("run-hero")! });
  assert.doesNotMatch(render(), /aria-label="修订任务/);
  assert.match(
    render(),
    /aria-label="查看任务 Independent iteration 的修订历史"/,
  );
});
