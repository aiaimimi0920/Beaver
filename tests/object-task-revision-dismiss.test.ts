import assert from "node:assert/strict";
import test from "node:test";
import { revisionDismissal } from "../src/ui/object-tasks/ObjectTaskRevisionDialog";
import { ObjectTaskRevision } from "../src/ui/object-tasks/object-task-revision";
import {
  deferred,
  editedRevision,
  revisionReceipt,
  revisionRequest,
} from "./fixtures/object-task-revisions";
import {
  cancelledObjectTaskSnapshot,
  objectTaskSnapshot,
} from "./fixtures/object-tasks";

const dismiss = (session: ObjectTaskRevision) =>
  revisionDismissal(session.getSnapshot(), session.taskId);

const ignored = () => {
  throw new Error("Unexpected native operation");
};

test("only a raw draft difference or a reason requires discard confirmation", () => {
  const revision = new ObjectTaskRevision(
    "p",
    objectTaskSnapshot(),
    "medium",
    ignored,
    async () => true,
  );
  assert.equal(dismiss(revision), null);
  const saved = structuredClone(revision.getSnapshot().definition);

  revision.updateDefinition({ prompt: saved.prompt + "\n " });
  assert.equal(dismiss(revision), "discard");
  revision.updateDefinition({ ...saved, dependsOn: [...saved.dependsOn] });
  assert.equal(dismiss(revision), null);

  revision.updateReason("　");
  assert.equal(dismiss(revision), "discard");
  revision.updateReason("");
  assert.equal(dismiss(revision), null);
  assert.equal(
    revisionDismissal(
      { ...revision.getSnapshot(), promptSource: "同一内容、已选择历史来源" },
      "medium",
    ),
    "discard",
  );
});

test("read-only history never creates a close confirmation", () => {
  const revision = new ObjectTaskRevision(
    "p",
    cancelledObjectTaskSnapshot(),
    "medium",
    ignored,
    async () => true,
  );
  revision.updateDefinition({ prompt: "Cannot change frozen data" });
  revision.updateReason("Cannot change frozen reason");
  assert.equal(revision.getSnapshot().phase, "readonly");
  assert.equal(dismiss(revision), null);
});

test("review and conflict retain the same draft and reason until deliberate adoption", async () => {
  const latest = objectTaskSnapshot();
  latest.planRevision = 2;
  Object.assign(
    latest.tasks.find((task) => task.id === "medium")!,
    {
      revision: 1,
      prompt: "Remote prompt",
    },
  );
  let submissions = 0;
  const revision = editedRevision(async (method) => {
    if (method === "objectTask.snapshot") return latest;
    assert.equal(method, "objectTask.revisePlanned");
    submissions++;
    throw new Error("OBJECT_TASK_REVISION_CONFLICT");
  });
  assert.equal(revision.review(), true);
  assert.equal(dismiss(revision), "discard");
  assert.equal(submissions, 0);
  await revision.submit();
  assert.equal(revision.getSnapshot().phase, "conflict");
  assert.equal(dismiss(revision), "discard");
  assert.equal(revision.rebase(), true);
  assert.equal(dismiss(revision), "discard");
  assert.deepEqual(
    revision.getSnapshot().definition,
    revisionRequest.definition,
  );
  assert.equal(revision.getSnapshot().reason, revisionRequest.reason);
  assert.equal(submissions, 1);
});

test("pending and failed transports are not labelled as an unsent draft; exact retry still works", async () => {
  const first = deferred<unknown>();
  const sent: unknown[] = [];
  const revision = editedRevision(async (method, input) => {
    if (method === "objectTask.revisions") return [revisionReceipt];
    assert.equal(method, "objectTask.revisePlanned");
    sent.push(input);
    return sent.length === 1 ? first.promise : revisionReceipt;
  });
  assert.equal(revision.review(), true);
  const pending = revision.submit();
  assert.equal(dismiss(revision), "pending");
  assert.deepEqual(sent, [revisionRequest]);
  first.reject(new Error("Synthetic transport dropped before a receipt"));
  assert.equal(await pending, null);
  assert.equal(dismiss(revision), "unverified");
  assert.deepEqual(await revision.submit(), revisionReceipt);
  assert.deepEqual(sent, [revisionRequest, revisionRequest]);
  assert.equal(dismiss(revision), null);
});
