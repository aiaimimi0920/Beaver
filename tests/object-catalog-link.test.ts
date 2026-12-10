import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { parseObjectCatalog } from "../src/shared/object-catalog";
import { ObjectCatalogDetails } from "../src/ui/object-preview/ObjectCatalogDetails";
import assert from "node:assert/strict";
import test from "node:test";
import { ObjectCatalogLink } from "../src/ui/object-preview/object-catalog-link";

const record = (id: string, projectId = "project") => ({
  id,
  projectId,
  name: `Record ${id}`,
  components: [],
  files: [],
  references: [],
  versions: [],
});

function fixture() {
  const reads: {
    method: string;
    input: unknown;
    resolve: (value: unknown) => void;
    reject: (error: Error) => void;
  }[] = [];
  const session = new ObjectCatalogLink(
    (method, input) =>
      new Promise((resolve, reject) => {
        reads.push({ method, input, resolve, reject });
      }),
  );
  return { session, reads };
}

test("doesn't prefetch and sends one exact read per pending same-project target", async () => {
  const { session, reads } = fixture();
  assert.equal(reads.length, 0);
  assert.equal(session.getSnapshot(), null);
  const first = session.open("search", "project", "cave");
  await session.open("search", "project", "cave");
  assert.equal(reads.length, 1);
  assert.equal(reads[0]!.method, "object.get");
  assert.deepEqual(reads[0]!.input, { projectId: "project", objectId: "cave" });
  reads[0]!.resolve(record("cave"));
  await first;
  assert.equal(session.getSnapshot()?.object?.id, "cave");
});

test("reuses a superseded pending request only when explicitly selecting it again in the same scope", async () => {
  const { session, reads } = fixture();
  const older = session.open("search", "project", "cave");
  const another = session.open("search", "project", "parent");
  const repeated = session.open("search", "project", "cave");
  assert.equal(reads.length, 2);
  reads[1]!.resolve(record("parent"));
  await another;
  assert.equal(session.getSnapshot()?.phase, "loading");
  assert.equal(session.getSnapshot()?.targetId, "cave");
  reads[0]!.resolve(record("cave"));
  await Promise.all([older, repeated]);
  assert.equal(session.getSnapshot()?.object?.id, "cave");
});

test("navigation or reload invalidates earlier reads, even if the same target is clicked later", async () => {
  const { session, reads } = fixture();
  const previous = session.open("search", "project", "cave");
  session.clear();
  const next = session.open("search", "project", "cave");
  assert.equal(reads.length, 2);
  reads[0]!.resolve({ ...record("cave"), name: "Old result" });
  await previous;
  assert.equal(session.getSnapshot()?.phase, "loading");
  reads[1]!.resolve({ ...record("cave"), name: "Current result" });
  await next;
  assert.equal(session.getSnapshot()?.object?.name, "Current result");
  session.clear();
  assert.equal(session.getSnapshot(), null);
});

test("missing exact target and read failure leave the previously linked source usable", async () => {
  const { session, reads } = fixture();
  const shown = session.open("search", "project", "cave");
  reads[0]!.resolve(record("cave"));
  await shown;
  const missing = session.open("search", "project", "deleted");
  assert.equal(session.getSnapshot()?.object?.id, "cave");
  reads[1]!.resolve(null);
  await missing;
  assert.equal(session.getSnapshot()?.phase, "missing");
  assert.equal(session.getSnapshot()?.object?.id, "cave");
  const retry = session.open("search", "project", "deleted");
  reads[2]!.reject(Error("Bridge unavailable"));
  await retry;
  assert.equal(session.getSnapshot()?.phase, "error");
  assert.match(session.getSnapshot()?.message ?? "", /Bridge unavailable/);
  assert.equal(session.getSnapshot()?.object?.id, "cave");
});

test("wrong object and foreign project responses never become active details", async () => {
  const { session, reads } = fixture();
  const wrong = session.open("search", "project", "cave");
  reads[0]!.resolve(record("parent"));
  await wrong;
  assert.equal(session.getSnapshot()?.phase, "error");
  assert.equal(session.getSnapshot()?.object, undefined);
  const foreign = session.open("search", "project", "cave");
  reads[1]!.resolve(record("cave", "elsewhere"));
  await foreign;
  assert.equal(session.getSnapshot()?.phase, "error");
  assert.equal(session.getSnapshot()?.object, undefined);
});

test("a known exact catalog object opens its pinned version without another read", async () => {
  const { session, reads } = fixture();
  const origin = parseObjectCatalog([record("cave")], "project")[0]!;
  const known = {
    ...origin,
    versions: [
      { versionId: "old", manifest: {} },
      { versionId: "latest", manifest: {} },
    ],
  };
  await session.open("search", "project", "cave", "old", known);
  assert.deepEqual(reads, []);
  const first = session.getSnapshot()?.shownVersion;
  assert.equal(first?.id, "old");
  await session.open("search", "project", "cave", "old", known);
  const reopened = session.getSnapshot()?.shownVersion;
  assert.equal(reopened?.id, "old");
  assert.notEqual(reopened?.sequence, first?.sequence);
  session.clear();
  assert.equal(session.getSnapshot(), null);
});

test("a changing pinned intent reuses the same exact object read and keeps only the latest requested version", async () => {
  const { session, reads } = fixture();
  const prior = session.open("search", "project", "cave", "v1");
  const current = session.open("search", "project", "cave", "v2");
  assert.equal(reads.length, 1);
  assert.deepEqual(reads[0]!.input, { projectId: "project", objectId: "cave" });
  reads[0]!.resolve(record("cave"));
  await Promise.all([prior, current]);
  const shown = session.getSnapshot()?.shownVersion;
  assert.equal(shown?.id, "v2");

  const pending = session.open("search", "project", "other", "v3");
  assert.equal(session.getSnapshot()?.requestedVersionId, "v3");
  assert.equal(session.getSnapshot()?.shownVersion, shown);
  reads[1]!.reject(Error("read failed"));
  await pending;
  assert.equal(session.getSnapshot()?.requestedVersionId, "v3");
  assert.equal(session.getSnapshot()?.shownVersion, shown);
  assert.equal(session.getSnapshot()?.object?.id, "cave");
});

function detailVersion(versionId: string) {
  return {
    versionId,
    manifest: {
      schemaVersion: 1,
      projectId: "project",
      objectId: "cave",
      versionId,
      status: "accepted",
      name: "Cave",
      components: [],
      references: [],
      files: [
        {
          path: versionId + ".txt",
          role: "source",
          bytes: 3,
          sha256: "a".repeat(64),
        },
      ],
    },
  };
}

test("pinned details show only the exact historical version; a missing version is never substituted", () => {
  const [object] = parseObjectCatalog(
    [
      {
        ...record("cave"),
        versions: [detailVersion("v1"), detailVersion("v2")],
        references: [
          { projectId: "project", objectId: "next", versionId: "own-pin" },
          {
            projectId: "foreign",
            objectId: "foreign-object",
            versionId: "their-pin",
          },
        ],
      },
    ],
    "project",
  );
  const html = (initialVersionId?: string) =>
    renderToStaticMarkup(
      createElement(ObjectCatalogDetails, {
        object: object!,
        objects: [object!],
        currentProjectId: "project",
        initialVersionId,
        select: () => {},
      }),
    );
  assert.match(html("v1"), /<button[^>]*>v1\.txt<\/button>/);
  assert.doesNotMatch(html("v1"), /<button[^>]*>v2\.txt<\/button>/);
  assert.match(html("v1"), /aria-label="查看 next 的冻结版本 own-pin"/);
  assert.doesNotMatch(html("v1"), /<button[^>]*>foreign-object/);
  assert.match(html(), /<button[^>]*>v2\.txt<\/button>/);
  assert.match(html("removed"), /指定冻结版本 removed 不可用，未改用其他版本/);
  assert.doesNotMatch(
    html("removed"),
    /版本文件预览|<button[^>]*>v2\.txt<\/button>/,
  );
});
