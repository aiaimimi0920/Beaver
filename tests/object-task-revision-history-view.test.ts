import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { ObjectTaskDefinition } from "../src/shared/object-task-revisions";
import { ObjectTaskRevisionHistory } from "../src/ui/object-tasks/ObjectTaskRevisionHistory";
import { ObjectTaskRevisionHistoryStore } from "../src/ui/object-tasks/object-task-revision-history";
import {
  compactRevisionHistory,
  filterRevisionHistory,
} from "../src/ui/object-tasks/object-task-revision-history-view";
import { revisionReceipt } from "./fixtures/object-task-revisions";

function archive(size: number) {
  const definition = (n: number): ObjectTaskDefinition => ({
    ...revisionReceipt.before,
    title: `Draft-title-${n}`,
    prompt: `Body-match-${n}`,
    acceptance: `Criterion-${n}`,
    pendingPlanning: `Pending-plan-${n}`,
    dependsOn: [`Requires-${n}`],
    requirement: n === 0 ? "optional" : "required",
  });
  return Array.from({ length: size }, (_, i) => ({
    ...revisionReceipt,
    requestId: `receipt-${i}`,
    previousTaskRevision: i,
    taskRevision: i + 1,
    previousPlanRevision: i + 1,
    planRevision: i + 2,
    before: definition(i),
    after: definition(i + 1),
    reason: `Reason-${i}`,
    affectedTaskIds: [revisionReceipt.taskId, `Impact-${i}`],
  }));
}

test("short histories remain unchanged while deeply dependent histories defer even with fewer rows", () => {
  assert.equal(compactRevisionHistory(archive(6)), false);
  const entry = archive(1)[0]!;
  const dependsOn = Array.from({ length: 350 }, (_, i) => `depends-${i}`);
  assert.equal(
    compactRevisionHistory([
      {
        ...entry,
        before: { ...entry.before, dependsOn },
        after: { ...entry.after, dependsOn },
      },
    ]),
    true,
  );
});

test("local history lookup covers unopened frozen text/metadata and keeps exact record identities and order", () => {
  const entries = archive(32);
  assert.equal(filterRevisionHistory(entries, "   "), entries);
  assert.deepEqual(
    filterRevisionHistory(entries, "BODY-MATCH-31"),
    entries.slice(30, 32),
  );
  for (const field of [
    "draft-title-31",
    "criterion-31",
    "pending-plan-31",
    "requires-31",
  ])
    assert.deepEqual(
      filterRevisionHistory(entries, field),
      entries.slice(30, 32),
    );
  for (const field of [
    "reason-31",
    "receipt-31",
    "impact-31",
    "任务版本 31 → 32",
    "计划版本 32 → 33",
  ])
    assert.equal(filterRevisionHistory(entries, field)[0], entries[31]);
  assert.deepEqual(
    filterRevisionHistory(entries, "可选工作"),
    entries.slice(0, 1),
  );
  assert.equal(
    filterRevisionHistory(entries, "2026-09-23").length,
    entries.length,
  );
  assert.equal(
    filterRevisionHistory(entries, "项目所有者").length,
    entries.length,
  );
  assert.deepEqual(filterRevisionHistory(entries, "Never included"), []);
});

test("a large loaded dialog keeps every native summary and read error without eagerly rendering a comparison", async () => {
  const entries = archive(40);
  let calls = 0;
  const store = new ObjectTaskRevisionHistoryStore(
    "p",
    "medium",
    async (method, input) => {
      assert.equal(method, "objectTask.revisions");
      assert.deepEqual(input, { projectId: "p", taskId: "medium" });
      if (++calls > 1) throw new Error("synthetic read outage");
      return entries;
    },
  );
  assert.ok(await store.load());
  assert.equal(await store.load(), false);
  const markup = renderToStaticMarkup(
    createElement(ObjectTaskRevisionHistory, { store }),
  );
  assert.equal((markup.match(/<summary\b/g) ?? []).length, entries.length);
  assert.match(markup, /<input[^>]*type="search"/);
  assert.match(markup, /synthetic read outage/);
  assert.doesNotMatch(markup, /aria-label="任务定义修订对比"|Body-match-40/);
  assert.equal(store.getSnapshot().entries[39]?.after.prompt, "Body-match-40");
  assert.equal(calls, 2);
});
