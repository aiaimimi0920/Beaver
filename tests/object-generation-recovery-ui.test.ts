import assert from "node:assert/strict";
import test from "node:test";
import {
  objectTaskDraftSchema,
  type ObjectTaskDraft,
  type ObjectTaskCommitReceipt,
} from "../src/shared/object-tasks";
import { ObjectGenerationSession } from "../src/ui/object-preview/object-generation-session";
import { deferred } from "./fixtures/object-attempts";

const project = "project";
const oldId = "generation-old";
const key = "beaver.object-generation.v1." + project;
const fields = {
  name: "Moon sign",
  category: "场景",
  prompt: "Make one moon sign",
  acceptance: "Keep the base",
};
const cas = "OBJECT_TASK_PLAN_REVISION_CONFLICT";

function fixture(phase: "save" | "commit" | "lost") {
  const raw = new Map<string, string>();
  const drafts = new Map<string, ObjectTaskDraft>();
  const receipts = new Map<string, ObjectTaskCommitReceipt>();
  const calls: { method: string; input: Record<string, unknown> }[] = [];
  let planRevision = 1;
  let advance = phase !== "lost";
  let lose = phase === "lost";
  let viewDraft: (() => unknown) | undefined;
  let late: ReturnType<typeof deferred<void>> | undefined;
  const storage = {
    getItem: (id: string) => raw.get(id) ?? null,
    setItem: (id: string, value: string) => void raw.set(id, value),
  };
  const api = async (method: string, value: unknown): Promise<unknown> => {
    const input = structuredClone(value as Record<string, unknown>);
    calls.push({ method, input });
    assert.equal(input.projectId, project);
    const id = String(input.draftId);
    if (method === "objectTask.snapshot")
      return {
        planRevision,
        tasks: [],
        runs: [],
        assumptions: [],
        dispatchControls: [],
        coarseDispatchControls: [],
      };
    if (method === "objectTask.getDraft")
      return viewDraft ? viewDraft() : structuredClone(drafts.get(id) ?? null);
    if (method === "objectTask.saveDraft") {
      if (advance && phase === "save") {
        advance = false;
        planRevision++;
      }
      if (input.expectedPlanRevision !== planRevision) throw new Error(cas);
      assert.equal(input.expectedRevision, 0);
      assert.equal(drafts.has(id), false);
      const draft = objectTaskDraftSchema.parse({
        projectId: project,
        id,
        revision: 1,
        planRevision,
        plan: input.plan,
      });
      drafts.set(id, draft);
      return structuredClone(draft);
    }
    if (method === "objectTask.commit") {
      const requestId = String(input.requestId);
      const saved = receipts.get(requestId);
      if (saved) {
        assert.equal(saved.draftId, id);
        assert.equal(saved.previousPlanRevision, input.expectedPlanRevision);
        assert.equal(saved.draftRevision, input.expectedDraftRevision);
        const delay = late;
        late = undefined;
        if (delay) await delay.promise;
        return structuredClone(saved);
      }
      if (advance && phase === "commit") {
        advance = false;
        planRevision++;
      }
      if (input.expectedPlanRevision !== planRevision) throw new Error(cas);
      const draft = drafts.get(id);
      assert(draft);
      assert.equal(draft.revision, input.expectedDraftRevision);
      const created: ObjectTaskCommitReceipt = {
        projectId: project,
        draftId: id,
        requestId,
        draftRevision: draft.revision,
        previousPlanRevision: planRevision,
        planRevision: ++planRevision,
        objectIds: draft.plan.objects.map((obj) => obj.id),
        taskIds: draft.plan.tasks.map((task) => task.id),
        runs: [
          {
            id: "run-" + receipts.size,
            projectId: project,
            objectId: id + ".object",
            mediumTaskId: id + ".medium",
            baselineVersionId: null,
            status: "planned",
            revision: 0,
          },
        ],
      };
      receipts.set(requestId, created);
      drafts.set(id, { ...draft, revision: 2, committedRequestId: requestId });
      if (lose) {
        lose = false;
        throw new Error("receipt lost");
      }
      return structuredClone(created);
    }
    throw new Error(method);
  };
  return {
    raw,
    storage,
    api,
    drafts,
    receipts,
    calls,
    latest: (next: number) => {
      planRevision = next;
    },
    overrideLookup: (next?: () => unknown) => {
      viewDraft = next;
    },
    delayReceipt: () => {
      late = deferred<void>();
      return late;
    },
    session: () => new ObjectGenerationSession(project, api, storage, oldId),
  };
}

for (const phase of ["save", "commit"] as const) {
  test(`known obsolete ${phase} offers only read-only recovery, explicit copy, then explicit create`, async () => {
    const f = fixture(phase);
    const first = f.session();
    first.edit(fields);
    await first.submit();
    assert.match(first.getSnapshot().error, new RegExp(cas));
    assert.equal(f.receipts.size, 0);
    assert.equal(f.drafts.has(oldId), phase === "commit");
    const original = f.raw.get(key);
    const savedRemote = structuredClone(f.drafts.get(oldId));
    const reopened = f.session();
    const start = f.calls.length;
    assert.equal(await reopened.editableCopy(), false);
    assert.equal(f.calls.length, start);
    await reopened.reconcile();
    assert.equal(reopened.getSnapshot().recovery.kind, "copy");
    assert.deepEqual(
      f.calls.slice(start).map((call) => call.method),
      ["objectTask.snapshot", "objectTask.getDraft"],
    );
    assert.deepEqual(f.calls.at(-1)?.input, {
      projectId: project,
      draftId: oldId,
    });
    assert.equal(f.raw.get(key), original);
    assert(await reopened.editableCopy());
    const edited = reopened.getSnapshot().saved;
    assert.notEqual(edited.id, oldId);
    assert.equal(edited.pending, null);
    assert.deepEqual(edited.fields, fields);
    assert.equal(f.raw.get(key + ".replaced." + oldId), original);
    assert.deepEqual(f.drafts.get(oldId), savedRemote);
    assert.deepEqual(
      f.calls.slice(start).map((call) => call.method),
      [
        "objectTask.snapshot",
        "objectTask.getDraft",
        "objectTask.snapshot",
        "objectTask.getDraft",
      ],
    );
    assert.equal(f.receipts.size, 0);
    reopened.edit({ prompt: "Keep the moon sign and add a base" });
    await reopened.submit();
    assert.equal(f.receipts.size, 1);
    assert.equal(reopened.getSnapshot().saved.receipt?.requestId, edited.id);
    assert.equal(reopened.getSnapshot().saved.receipt?.previousPlanRevision, 2);
    assert.equal(f.receipts.has(oldId), false);
  });
}

test("exact locked draft only permits recovering the immutable original receipt", async () => {
  const f = fixture("lost");
  const session = f.session();
  session.edit(fields);
  await session.submit();
  assert.match(session.getSnapshot().error, /receipt lost/);
  await session.reconcile();
  assert.equal(session.getSnapshot().recovery.kind, "committed");
  assert.equal(await session.editableCopy(), false);
  assert.equal(f.receipts.size, 1);
  await session.submit();
  const commits = f.calls.filter(
    ({ method }) => method === "objectTask.commit",
  );
  assert.deepEqual(commits[0]?.input, commits[1]?.input);
  assert.equal(session.getSnapshot().saved.receipt?.requestId, oldId);
  assert.equal(f.receipts.size, 1);
});

test("ambiguous, malformed, or lagged authority never enables an editable copy", async () => {
  const f = fixture("commit");
  const session = f.session();
  session.edit(fields);
  await session.submit();
  const original = f.raw.get(key);
  const valid = f.drafts.get(oldId)!;
  for (const lookup of [
    () => undefined,
    () => ({ ...valid, projectId: "other" }),
    () => ({ ...valid, id: "generation-foreign" }),
    () => ({ ...valid, revision: 3 }),
    () => ({ ...valid, planRevision: 99 }),
    () => {
      throw new Error("read unavailable");
    },
  ]) {
    f.overrideLookup(lookup);
    await session.reconcile();
    assert.equal(session.getSnapshot().recovery.kind, "unknown");
    assert.equal(await session.editableCopy(), false);
    assert.equal(f.raw.get(key), original);
  }
  f.overrideLookup();
  f.latest(1);
  await session.reconcile();
  assert.equal(session.getSnapshot().recovery.kind, "retry");
  assert.equal(await session.editableCopy(), false);
  f.latest(0);
  await session.reconcile();
  assert.equal(session.getSnapshot().recovery.kind, "unknown");
  assert.equal(await session.editableCopy(), false);
  assert.equal(f.receipts.size, 0);
});

test("taking an editable copy rechecks the proof and stops on a changed exact draft", async () => {
  const f = fixture("commit");
  const session = f.session();
  session.edit(fields);
  await session.submit();
  await session.reconcile();
  assert.equal(session.getSnapshot().recovery.kind, "copy");
  const saved = f.raw.get(key);
  f.overrideLookup(() => ({
    ...f.drafts.get(oldId),
    committedRequestId: oldId,
    revision: 2,
  }));
  assert.equal(await session.editableCopy(), false);
  assert.equal(session.getSnapshot().recovery.kind, "committed");
  assert.equal(f.raw.get(key), saved);
  assert.equal(f.raw.has(key + ".replaced." + oldId), false);
});

test("one stale local project generation cannot erase the latest form, even if its native receipt returns late", async () => {
  const f = fixture("lost");
  const old = f.session();
  old.edit(fields);
  await old.submit();
  const retrying = f.session();
  const staleDialog = f.session();
  const delayed = f.delayReceipt();
  const result = retrying.submit();
  await new Promise<void>((resolve) => setImmediate(resolve));
  assert.equal(f.calls.at(-1)?.method, "objectTask.commit");
  await old.submit();
  old.newDraft();
  old.edit({ prompt: "New working draft" });
  const current = f.raw.get(key);
  assert(current?.includes("New working draft"));
  delayed.resolve();
  await result;
  assert.equal(f.raw.get(key), current);
  const calls = f.calls.length;
  await staleDialog.submit();
  assert.equal(f.calls.length, calls);
  assert.match(staleDialog.getSnapshot().error, /其他窗口更新/);
  assert.equal(f.raw.get(key), current);
  assert.equal(
    f.session().getSnapshot().saved.fields.prompt,
    "New working draft",
  );
  assert.equal(f.receipts.size, 1);
});

test("the same obsolete ancestor derives one successor and a pending other window cannot change its copy", async () => {
  const f = fixture("save");
  const a = f.session();
  a.edit(fields);
  await a.submit();
  const frozen = f.raw.get(key)!;
  const b = f.session();
  await Promise.all([a.reconcile(), b.reconcile()]);
  assert(await a.editableCopy());
  assert.equal(await b.editableCopy(), false);
  const id = a.getSnapshot().saved.id;
  const independent = {
    getItem: (entry: string) => (entry === key ? bag : null),
    setItem: (entry: string, value: string) => {
      if (entry === key) bag = value;
    },
  };
  let bag = frozen;
  const c = new ObjectGenerationSession(project, f.api, independent, oldId);
  await c.reconcile();
  assert(await c.editableCopy());
  assert.equal(c.getSnapshot().saved.id, id);
});
