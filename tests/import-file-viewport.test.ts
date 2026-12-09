import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { FileSnapshot } from "../src/shared/object-import";
import {
  FrozenImportFiles,
  ImportFileGrouping,
} from "../src/ui/object-preview/ImportFileBrowser";
import {
  filterImportFiles,
  importFilePage,
  importFilePageSize,
  indexImportFileGroups,
} from "../src/ui/object-preview/import-file-viewport";

const source = "C:/offline-files";
const files = (count: number): FileSnapshot[] =>
  Array.from({ length: count }, (_, index) => {
    const relativePath = `meshes/fixture-${index}.glb`;
    return {
      sourcePath: source,
      relativePath,
      path: `${source}/${relativePath}`,
      kind: "model",
      bytes: index + 1,
      sha256: (index % 2 ? "a" : "b").repeat(64),
    };
  });

test("paging is only a view: every exact record and snapshot order survives", () => {
  const snapshot = Object.freeze(files(92));
  const size = importFilePageSize;
  const first = importFilePage(snapshot, -1);
  const middle = importFilePage(snapshot, 1);
  const last = importFilePage(snapshot, 1000);
  assert.deepEqual(
    [
      [first.start, first.end],
      [middle.start, middle.end],
      [last.start, last.end],
    ],
    [
      [0, size],
      [size, size * 2],
      [size * 2, 92],
    ],
  );
  const combined = [...first.files, ...middle.files, ...last.files];
  for (const [index, record] of combined.entries())
    assert.strictEqual(record, snapshot[index]);
  assert.equal(combined.length, snapshot.length);
  assert.deepEqual(importFilePage([], 9).files, []);
});

test("search finds off-page paths, including Windows separators, without changing identifiers", () => {
  const snapshot = files(105);
  assert.strictEqual(filterImportFiles(snapshot, "  "), snapshot);
  const direct = Object.freeze(snapshot[104]!);
  assert.deepEqual(filterImportFiles(snapshot, " FIXTURE-104.GLB "), [direct]);
  assert.strictEqual(
    filterImportFiles(
      snapshot,
      "C:\\OFFLINE-FILES\\MESHES\\FIXTURE-104.GLB",
    )[0],
    direct,
  );
  assert.deepEqual(filterImportFiles(snapshot, "*.glb"), []);
  assert.equal(snapshot.length, 105);
});

test("group membership uses full unmodified paths even for duplicate relative names", () => {
  const same = files(1)[0]!;
  const other = { ...same, path: `D:/other-root/${same.relativePath}` };
  const groups = [
    { id: "first", paths: [same.path] },
    { id: "other", paths: [other.path, same.path] },
  ];
  const lookup = indexImportFileGroups(groups);
  assert.strictEqual(lookup.get(same.path), groups[0]);
  assert.strictEqual(lookup.get(other.path), groups[1]);
  assert.equal(filterImportFiles([same, other], "d:\\other-root").length, 1);
  assert.equal(lookup.get(same.relativePath), undefined);
});

test("large grouping UI mounts only one bounded page and keeps the full count", () => {
  const all = files(1536);
  const groups = Array.from({ length: 16 }, (_, index) => ({
    id: `group-${index}`,
    name: `Fixture group ${index}`,
    paths: [all[index]!.path],
  }));
  const html = renderToStaticMarkup(
    createElement(ImportFileGrouping, {
      files: all,
      groups,
      assign: () => assert.fail("render changed a group"),
    }),
  );
  assert.match(html, /文件快照（1536 项）/);
  assert.match(html, /aria-label="筛选待分组文件路径"/);
  assert.match(html, /显示 1–40 \/ 1536 项/);
  assert.equal((html.match(/<select /g) ?? []).length, 40);
  assert.equal((html.match(/<option /g) ?? []).length, 40 * 17);
  assert.doesNotMatch(html, /fixture-1535\.glb/);
  assert.equal(all.length, 1536);
});

test("a normal small frozen receipt keeps all hashes and target identities without pagination controls", () => {
  const all = files(3);
  const html = renderToStaticMarkup(
    createElement(FrozenImportFiles, {
      files: all,
      groups: [{ id: "saved", name: "Saved fixture", paths: [all[0]!.path] }],
      identities: Object.fromEntries(
        all.map((file, i) => [file.path, `identity-fixture-${i}`]),
      ),
    }),
  );
  assert.equal((html.match(/<li>/g) ?? []).length, 3);
  assert.match(html, /冻结文件/);
  assert.match(html, /Saved fixture/);
  assert.match(html, /identity-fixture-2/);
  assert.ok(html.includes(all[2]!.sha256));
  assert.doesNotMatch(html, /下一页|筛选冻结文件路径/);
});
