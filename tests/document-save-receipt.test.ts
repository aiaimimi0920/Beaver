import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import test from "node:test";
import { saveExactDocument } from "../src/ui/document-save-receipt";

const path = "docs/世界.md";
const id = "creator-project";
const hash = (text: string) => createHash("sha256").update(text).digest("hex");
const input = {
  id,
  path,
  revision: hash("original"),
  text: "\uFEFF修订后的世界 · 🌲\r\n",
};
const ownText = input.text.slice(1);
const own = hash(ownText);
const task = {
  id: "12345678-1234-4234-b234-123456789abc",
  projectId: id,
  title: `编辑资料 · ${path}`,
  prompt: "人工编辑资料",
  status: "completed",
  baseline: { [path]: input.revision },
  changes: [{ path, before: input.revision, after: own }],
};

test("a saved draft retains its committed revision even if a second editor writes after the commit", async () => {
  const external = "另一份真实修改";
  let current = input.revision;
  let writes = 0;
  const write = async ({ revision }: typeof input) => {
    if (current !== revision) throw new Error("conflict");
    writes++;
    current = hash(external); // A different writer advanced the live revision.
    return task;
  };
  const saved = await saveExactDocument(
    input,
    async (request) => {
      assert.deepEqual(request, input);
      return write(input);
    },
    true,
  );
  assert.deepEqual(saved, { path, revision: own, text: ownText });
  assert.notEqual(saved.revision, current);
  const newerDraft = { ...input, text: "又写了一句", revision: own };
  await assert.rejects(
    saveExactDocument(newerDraft, async () => write(newerDraft), true),
    /conflict/,
  );
  assert.equal(current, hash(external));
  assert.equal(writes, 1);
});

test("legacy void uses exact normalized submitted bytes without affecting the submitted request", async () => {
  const twice = { ...input, text: "\uFEFF" + input.text };
  let requests = 0;
  const saved = await saveExactDocument(
    twice,
    async (request) => {
      requests++;
      assert.equal(request.text, twice.text);
    },
    false,
  );
  assert.deepEqual(saved, { path, revision: hash(input.text), text: ownText });
  assert.equal(requests, 1);
  await assert.rejects(
    saveExactDocument(input, async () => null, false),
    /草稿已保留/,
  );
});

test("foreign, incomplete and wrong after-hash task receipts never update the base", async () => {
  const invalid = [
    undefined,
    null,
    { ...task, id: "not an operation ID" },
    { ...task, status: "interrupted" },
    { ...task, projectId: "foreign" },
    { ...task, title: "编辑资料 · another.md" },
    { ...task, prompt: "other operation" },
    { ...task, baseline: {} },
    { ...task, changes: [] },
    { ...task, changes: [{ ...task.changes[0], path: "../another.md" }] },
    { ...task, changes: [{ ...task.changes[0], before: hash("foreign") }] },
    {
      ...task,
      changes: [{ ...task.changes[0], after: hash("unknown result") }],
    },
    { ...task, changes: [...task.changes, ...task.changes] },
  ];
  for (const raw of invalid)
    await assert.rejects(
      saveExactDocument(input, async () => raw, true),
      /草稿已保留/,
    );
});

test("a creation requires absent prior bytes and a true no-op requires the same hash", async () => {
  const creating = { ...input, revision: null };
  const output = { ...task, baseline: {}, changes: [{ path, after: own }] };
  assert.equal(
    (await saveExactDocument(creating, async () => output, true)).revision,
    own,
  );
  await assert.rejects(
    saveExactDocument(
      creating,
      async () => ({ ...output, baseline: { [path]: null } }),
      true,
    ),
    /草稿已保留/,
  );
  const noOp = { ...input, revision: own };
  const unchanged = { ...task, baseline: { [path]: own }, changes: [] };
  assert.deepEqual(await saveExactDocument(noOp, async () => unchanged, true), {
    path,
    revision: own,
    text: ownText,
  });
});
