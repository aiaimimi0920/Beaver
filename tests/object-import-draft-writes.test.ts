import assert from "node:assert/strict";
import test from "node:test";
import {
  createImportDraftWriter,
  loadImportDraft,
  saveImportDraft,
  type DraftStorage,
} from "../src/ui/object-preview/object-import-draft";
import { ObjectImportSession } from "../src/ui/object-preview/object-import-session";

const root = "C:/synthetic";
const a = root + "/assets/细节.png";
const b = root + "/image.png";

function memory() {
  const entries = new Map<string, string>();
  let writes = 0;
  let fail = false;
  const storage: DraftStorage = {
    getItem: (key) => entries.get(key) ?? null,
    setItem: (key, value) => {
      writes += 1;
      if (fail) throw new Error("synthetic quota");
      entries.set(key, value);
    },
  };
  return {
    storage,
    writes: () => writes,
    fail: (value: boolean) => {
      fail = value;
    },
  };
}

function files(...paths: string[]) {
  return {
    source: { kind: "files", paths: [root] },
    files: paths.map((path) => ({
      path,
      sourcePath: root,
      relativePath: path.slice(root.length + 1),
      kind: "image",
      bytes: 16,
      sha256: "a".repeat(64),
    })),
    digest: "b".repeat(64),
  };
}

test("temporary inspect state never rewrites the browser's existing equal draft", async () => {
  const disk = memory();
  const original = new ObjectImportSession("target", async () => undefined);
  original.selectFiles([root]);
  original.addFileGroup("Textures");
  const snapshot = original.getSnapshot();
  const initial = {
    ...snapshot,
    fileGroups: [{ id: "group-1", name: "Textures", paths: [a, b] }],
  };
  assert.equal(saveImportDraft("target", disk.storage, initial, "old"), "");
  const loaded = loadImportDraft("target", disk.storage).draft!;
  let response = files(a, b);
  const session = new ObjectImportSession(
    "target",
    async () => response,
    undefined,
    loaded,
  );
  const write = createImportDraftWriter("target", disk.storage, loaded);
  const stop = session.subscribe(() => write(session.getSnapshot(), "old"));

  assert.equal(saveImportDraft("target", disk.storage, initial, "new tab"), "");
  await session.inspectFiles();
  assert.equal(disk.writes(), 2);
  assert.equal(
    loadImportDraft("target", disk.storage).draft?.groupName,
    "new tab",
  );

  stop();
  // A reopened scope starts from the newest saved fields. An actual missing
  // file in its authority-facing response clears just that group reference.
  const latest = loadImportDraft("target", disk.storage).draft!;
  const reopened = new ObjectImportSession(
    "target",
    async () => response,
    undefined,
    latest,
  );
  const persist = createImportDraftWriter("target", disk.storage, latest);
  reopened.subscribe(() => persist(reopened.getSnapshot(), "new tab"));
  response = files(b);
  await reopened.inspectFiles();
  assert.equal(disk.writes(), 3);
  const trimmed = loadImportDraft("target", disk.storage).draft;
  assert.equal(trimmed?.groupName, "new tab");
  assert.deepEqual(trimmed?.fileGroups, [
    { id: "group-1", name: "Textures", paths: [b] },
  ]);
  await reopened.inspectFiles();
  assert.equal(disk.writes(), 3);
});

test("each real ordered draft field change persists isolated exact data", () => {
  const disk = memory();
  const session = new ObjectImportSession("target", async () => undefined);
  session.selectFiles([root, a, b]);
  const draft = session.getSnapshot();
  const groups = [
    { id: "group-1", name: "A", paths: [a, b] },
    { id: "group-2", name: "B", paths: [] },
  ];
  const write = createImportDraftWriter("target", disk.storage);
  const count = (n: number) => assert.equal(disk.writes(), n);
  write({ ...draft, fileGroups: groups }, " 未提交名称 ");
  count(1);
  write({ ...draft, fileGroups: structuredClone(groups) }, " 未提交名称 ");
  count(1);
  const reversed = [{ id: "group-1", name: "A", paths: [b, a] }, groups[1]!];
  write({ ...draft, fileGroups: reversed }, " 未提交名称 ");
  count(2);
  const swapped = [reversed[1]!, reversed[0]!];
  write({ ...draft, fileGroups: swapped }, " 未提交名称 ");
  count(3);
  const exact = { ...draft, fileGroups: swapped, selectedPaths: [b, a, root] };
  write(exact, " 未提交名称 ");
  count(4);
  assert.deepEqual(loadImportDraft("target", disk.storage).draft, {
    sourceMode: "files",
    path: "",
    sourceProjectId: "",
    selectedPaths: [b, a, root],
    fileGroups: swapped,
    objectId: "",
    versionId: "",
    groupName: " 未提交名称 ",
  });
  assert.equal(loadImportDraft("other", disk.storage).draft, undefined);
});

test("a failed equal write is retried and never counted as persisted", () => {
  const disk = memory();
  const session = new ObjectImportSession("target", async () => undefined);
  session.selectFiles([root]);
  const save = createImportDraftWriter("target", disk.storage);
  disk.fail(true);
  assert.match(save(session.getSnapshot(), "正在编辑"), /无法保存/);
  assert.match(save(session.getSnapshot(), "正在编辑"), /无法保存/);
  assert.equal(disk.writes(), 2);
  assert.equal(loadImportDraft("target", disk.storage).draft, undefined);
  disk.fail(false);
  assert.equal(save(session.getSnapshot(), "正在编辑"), "");
  assert.equal(save(session.getSnapshot(), "正在编辑"), "");
  assert.equal(disk.writes(), 3);
  assert.equal(
    loadImportDraft("target", disk.storage).draft?.groupName,
    "正在编辑",
  );
});
