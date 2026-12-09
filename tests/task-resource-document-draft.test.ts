import assert from "node:assert/strict";
import test from "node:test";
import {
  getResourceDraft,
  newResourceDraft,
  readResourceDocument,
  settleResourceDraft,
  storeResourceDraft,
} from "../src/ui/task-resource-document-draft";

const first = {
  projectId: "project-one",
  taskId: "task-one",
  path: "docs/same.md",
};
const anotherProject = { ...first, projectId: "project-two" };
const anotherTask = { ...first, taskId: "task-two" };
function memory(): Storage {
  const content = new Map<string, string>();
  return {
    get length() {
      return content.size;
    },
    key: (index) => [...content.keys()][index] ?? null,
    clear: () => content.clear(),
    getItem: (key) => content.get(key) ?? null,
    setItem: (key, value) => {
      content.set(key, value);
    },
    removeItem: (key) => {
      content.delete(key);
    },
  };
}
const draft = (text: string, scope = first) =>
  newResourceDraft(scope.projectId, {
    path: scope.path,
    revision: "a".repeat(64),
    text,
  });

test("a delayed receipt marks just A, independently from a newer durable B", async () => {
  const storage = memory();
  const a = draft("submitted A");
  const b = draft("new unsaved B");
  storeResourceDraft(storage, first, a);
  storeResourceDraft(storage, first, b);
  await settleResourceDraft(storage, first, a);
  assert.deepEqual(await getResourceDraft(storage, first), b);
  await settleResourceDraft(storage, first, b);
  assert.equal(await getResourceDraft(storage, first), null);
});

test("same relative path in another task or project has independent draft and settlement", async () => {
  const storage = memory();
  const a = draft("one");
  const b = draft("another project", anotherProject);
  const c = draft("another task", anotherTask);
  storeResourceDraft(storage, first, a);
  storeResourceDraft(storage, anotherProject, b);
  storeResourceDraft(storage, anotherTask, c);
  await settleResourceDraft(storage, first, a);
  assert.equal(await getResourceDraft(storage, first), null);
  assert.deepEqual(await getResourceDraft(storage, anotherProject), b);
  assert.deepEqual(await getResourceDraft(storage, anotherTask), c);
});

test("legacy drafts remain readable without rewriting the retained source bytes", async () => {
  const storage = memory();
  const key = "beaver.task-document." + first.taskId + "." + first.path;
  const original = JSON.stringify({
    path: first.path,
    text: "legacy",
    revision: "a".repeat(64),
  });
  storage.setItem(key, original);
  const old = await getResourceDraft(storage, first);
  assert.ok(old);
  assert.equal(old.text, "legacy");
  assert.equal(storage.getItem(key), original);
  await settleResourceDraft(storage, first, old);
  assert.equal(await getResourceDraft(storage, first), null);
  assert.equal(storage.getItem(key), original);
});

test("mismatched read or failed settlement never discards editable content", async () => {
  const storage = memory();
  const a = draft("old");
  const b = draft("still unsaved");
  storeResourceDraft(storage, first, a);
  storeResourceDraft(storage, first, b);
  const write = storage.setItem;
  storage.setItem = () => {
    throw new Error("synthetic browser quota");
  };
  await assert.rejects(settleResourceDraft(storage, first, b), /browser quota/);
  storage.setItem = write;
  assert.deepEqual(await getResourceDraft(storage, first), b);
  assert.throws(
    () => readResourceDocument(first.path, { ...b, path: "docs/other.md" }),
    /路径/,
  );
});

test("only one acknowledgement marker is used per exact scope", async () => {
  const storage = memory();
  for (let i = 0; i < 10; i++) {
    const current = draft("draft " + i);
    storeResourceDraft(storage, first, current);
    await settleResourceDraft(storage, first, current);
    assert.equal(await getResourceDraft(storage, first), null);
    assert.equal(storage.length, 2);
  }
});
