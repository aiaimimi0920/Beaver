import assert from "node:assert/strict";
import test from "node:test";
import {
  beginDocumentRead,
  editSelectedDocument,
  finishDocumentRead,
  selectCachedDocument,
  type DocumentContents,
  type DocumentEditorState,
} from "../src/ui/document-read-intent";

const a = "docs/a.md";
const b = "docs/b.md";
const c = "docs/c.md";
const document = (
  path: string,
  revision: string,
  text = `text ${revision}`,
): DocumentContents => ({ path, revision, text });
const initial = (): DocumentEditorState => ({
  selected: "",
  documents: {},
  drafts: {},
  read: null,
});

test("late document selection does not redirect the next typed edit", () => {
  const slow = { path: a, reload: false };
  const fast = { path: b, reload: false };
  let state = beginDocumentRead(initial(), slow);
  assert.equal(state.selected, a);
  state = beginDocumentRead(state, fast);
  assert.equal(state.selected, b);
  assert.equal(state.documents[b], undefined);
  state = finishDocumentRead(state, fast, { document: document(b, "b1") });
  state = editSelectedDocument(state, b, "typed in B");
  assert.strictEqual(
    finishDocumentRead(state, slow, { document: document(a, "a1") }),
    state,
  );
  assert.strictEqual(
    finishDocumentRead(state, slow, { message: "old" }),
    state,
  );
  state = editSelectedDocument(state, b, "typed in B again");
  assert.deepEqual(state.drafts, { [b]: "typed in B again" });
});

test("switching back to the same path does not authorize the first read", () => {
  const old = { path: a, reload: false };
  const next = { path: a, reload: false };
  const state = beginDocumentRead(
    beginDocumentRead(beginDocumentRead(initial(), old), {
      path: b,
      reload: false,
    }),
    next,
  );
  assert.strictEqual(
    finishDocumentRead(state, old, { document: document(a, "old") }),
    state,
  );
  const resolved = finishDocumentRead(state, next, {
    document: document(a, "new"),
  });
  assert.equal(resolved.documents[a]?.revision, "new");
  assert.equal(resolved.read, null);
});

test("selecting a cached document cancels the authority of a pending read", () => {
  const slow = { path: a, reload: false };
  const start = { ...initial(), documents: { [b]: document(b, "b1") } };
  const state = selectCachedDocument(beginDocumentRead(start, slow), b);
  assert.equal(state.selected, b);
  assert.equal(state.documents[b]?.text, "text b1");
  assert.strictEqual(
    finishDocumentRead(state, slow, { document: document(a, "a1") }),
    state,
  );
});

test("editing again after confirming reload preserves draft and original CAS base", () => {
  const intent = { path: c, reload: true };
  const base = document(c, "c1");
  const start: DocumentEditorState = {
    ...initial(),
    selected: c,
    documents: { [c]: base },
    drafts: { [c]: "prior unsaved content" },
  };
  let state = beginDocumentRead(start, intent);
  state = editSelectedDocument(state, c, "fresh typed content");
  state = editSelectedDocument(state, c, "prior unsaved content");
  assert.deepEqual(state.read, { status: "editedDuringReload" });
  assert.strictEqual(
    finishDocumentRead(state, intent, { document: document(c, "c2") }),
    state,
  );
  assert.equal(state.drafts[c], "prior unsaved content");
  assert.strictEqual(state.documents[c], base);
});

test("confirmed same-path reload removes only that draft when there are no new edits", () => {
  const intent = { path: c, reload: true };
  const start: DocumentEditorState = {
    ...initial(),
    selected: c,
    documents: { [c]: document(c, "c1"), [b]: document(b, "b1") },
    drafts: { [c]: "unsaved C", [b]: "unsaved B" },
  };
  const pending = beginDocumentRead(start, intent);
  assert.strictEqual(editSelectedDocument(pending, b, "not visible"), pending);
  const resolved = finishDocumentRead(pending, intent, {
    document: document(c, "c2"),
  });
  assert.deepEqual(resolved.drafts, { [b]: "unsaved B" });
  assert.equal(resolved.documents[c]?.revision, "c2");
  assert.equal(resolved.read, null);
});

test("read failures and a wrong returned path keep the prior draft unchanged", () => {
  const intent = { path: c, reload: true };
  const start: DocumentEditorState = {
    ...initial(),
    selected: c,
    documents: { [c]: document(c, "c1") },
    drafts: { [c]: "keep this" },
  };
  const pending = beginDocumentRead(start, intent);
  for (const outcome of [
    { message: "temporarily unavailable" },
    { document: document(a, "invalid") },
  ]) {
    const state = finishDocumentRead(pending, intent, outcome);
    assert.equal(state.read?.status, "error");
    assert.strictEqual(state.drafts, start.drafts);
    assert.strictEqual(state.documents, start.documents);
    assert.equal(state.selected, c);
  }
});

test("another project instance cannot apply a late read to the same path", () => {
  const projectA = { path: a, reload: false };
  const projectB = { path: a, reload: false };
  const first = beginDocumentRead(initial(), projectA);
  const second = beginDocumentRead(initial(), projectB);
  const payload = { document: document(a, "project-A") };
  assert.equal(
    finishDocumentRead(first, projectA, payload).documents[a]?.revision,
    "project-A",
  );
  assert.strictEqual(finishDocumentRead(second, projectA, payload), second);
});
