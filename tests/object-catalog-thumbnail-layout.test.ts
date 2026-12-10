import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  catalogThumbnailLayout,
  defaultCatalogThumbnailSize,
  ObjectCatalogGrid,
} from "../src/ui/object-preview/ObjectCatalogGrid";
import { objectCatalogRecordSchema } from "../src/shared/object-catalog";

const projectId = "synthetic";
const versionId = "frozen-v1";
const target = {
  schemaVersion: 1,
  id: "main",
  projectId,
  objectId: "main",
  versionId,
  name: "Synthetic scene",
  category: "场景",
  tags: ["Fixture"],
  status: "captured",
  components: [],
  references: [],
  files: [
    {
      path: "scene/demo.tscn",
      role: "source",
      bytes: 24,
      sha256: "a".repeat(64),
    },
  ],
};
const object = objectCatalogRecordSchema.parse({
  id: target.objectId,
  projectId,
  name: target.name,
  category: target.category,
  tags: target.tags,
  components: [],
  references: [],
  files: [{ path: target.files[0]!.path, role: "source" }],
  versions: [
    {
      versionId,
      manifest: {
        schemaVersion: target.schemaVersion,
        projectId: target.projectId,
        objectId: target.objectId,
        versionId,
        name: target.name,
        category: target.category,
        tags: target.tags,
        status: target.status,
        components: target.components,
        references: target.references,
        files: target.files,
      },
    },
  ],
});
const props = {
  objects: [object],
  selected: object.id,
  filter: "全部" as const,
  tags: ["fixture"],
  search: "scene/demo.tscn",
  select: () => {},
};

test("workspace size is inherited; existing standalone size override is still exact", () => {
  assert.equal(defaultCatalogThumbnailSize, 240);
  const inherited = renderToStaticMarkup(
    createElement(
      "section",
      { style: catalogThumbnailLayout(360) },
      createElement(ObjectCatalogGrid, props),
    ),
  );
  assert.match(inherited, /--op-catalog-thumbnail-size:360px/);
  assert.match(
    inherited,
    /repeat\(auto-fill, minmax\(0, min\(var\(--op-catalog-thumbnail-size, 240px\), 100%\)\)\)/,
  );
  const standalone = renderToStaticMarkup(
    createElement(ObjectCatalogGrid, { ...props, thumbnailSize: 180 }),
  );
  assert.match(
    standalone,
    /repeat\(auto-fill, minmax\(0, min\(180px, 100%\)\)\)/,
  );
  for (const html of [inherited, standalone]) {
    assert.match(html, /aria-pressed="true"/);
    assert.match(html, /Synthetic scene/);
    assert.match(html, /等待读取冻结场景缓存/);
  }
});

test("new catalog content still independently updates search, tag and category results", () => {
  const snapshot = {
    ...object,
    category: "模型",
    tags: ["New"],
    revision: object.revision,
  };
  const show = (filter: "场景" | "模型", tags: string[]) =>
    renderToStaticMarkup(
      createElement(ObjectCatalogGrid, {
        ...props,
        objects: [snapshot],
        filter,
        tags,
      }),
    );
  assert.match(show("模型", ["new"]), /Synthetic scene/);
  assert.match(show("场景", ["new"]), /没有匹配的对象/);
  assert.match(show("模型", ["fixture"]), /没有匹配的对象/);
});
