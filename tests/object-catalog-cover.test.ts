import assert from "node:assert/strict";
import test from "node:test";
import { Children, createElement, isValidElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { objectCatalogRecordSchema } from "../src/shared/object-catalog";
import { ObjectCatalogDetails } from "../src/ui/object-preview/ObjectCatalogDetails";
import { ObjectCatalogGrid } from "../src/ui/object-preview/ObjectCatalogGrid";

const art = objectCatalogRecordSchema.parse({
  id: "cover-object",
  projectId: "synthetic-a",
  name: "Cover object",
  thumbnailPath: "art/cover sheet.png",
  revision: 3,
  components: [],
  files: [],
  references: [],
  versions: [],
});

function nativeAssetOrigin(check: () => void) {
  const previous = Object.getOwnPropertyDescriptor(globalThis, "window");
  Object.defineProperty(globalThis, "window", {
    configurable: true,
    value: { __TAURI__: {} },
  });
  try {
    check();
  } finally {
    if (previous) Object.defineProperty(globalThis, "window", previous);
    else Reflect.deleteProperty(globalThis, "window");
  }
}

const gridProps = (object: typeof art) => ({
  objects: [object],
  filter: "全部" as const,
  search: "",
  tags: [],
  thumbnailSize: 170,
  select: () => {},
});

function liveCoverKey(node: ReactNode): string | null | undefined {
  if (!isValidElement<{ className?: string; children?: ReactNode }>(node))
    return;
  const { className, children } = node.props;
  if (className === "op-object-cover") {
    assert.ok(isValidElement(children));
    return children.key;
  }
  for (const child of Children.toArray(children)) {
    const key = liveCoverKey(child);
    if (key !== undefined) return key;
  }
}

test("the card's missing-cover state is owned by its live resource identity", () =>
  nativeAssetOrigin(() => {
    const key = (object: typeof art) =>
      liveCoverKey(ObjectCatalogGrid(gridProps(object)));
    const before = key(art);
    const repaired = { ...art, revision: 4 };
    assert.equal(
      before,
      "http://beaver-asset.localhost/synthetic-a/art/cover%20sheet.png?v=3",
    );
    assert.notEqual(key(repaired), before);
    assert.equal(
      key({ ...repaired, name: "Same file", tags: ["equivalent"] }),
      key(repaired),
    );
    assert.notEqual(
      key({ ...repaired, projectId: "synthetic-b" }),
      key(repaired),
    );
    assert.notEqual(
      key({ ...repaired, thumbnailPath: "art/other.png" }),
      key(repaired),
    );
  }));

test("card and details use the same scoped asset; an unassigned cover opens no image", () =>
  nativeAssetOrigin(() => {
    const object = { ...art, projectId: "synthetic-b", revision: 4 };
    const detail = (object: typeof art) =>
      renderToStaticMarkup(
        createElement(ObjectCatalogDetails, {
          object,
          objects: [object],
          currentProjectId: object.projectId,
          select: () => {},
        }),
      );
    const grid = (object: typeof art) =>
      renderToStaticMarkup(createElement(ObjectCatalogGrid, gridProps(object)));
    const expected =
      'src="http://beaver-asset.localhost/synthetic-b/art/cover%20sheet.png?v=4"';
    assert.ok(grid(object).includes(expected));
    assert.ok(detail(object).includes(expected));
    assert.doesNotMatch(grid({ ...object, thumbnailPath: null }), /<img/);
    assert.doesNotMatch(detail({ ...object, thumbnailPath: null }), /<img/);
  }));

test("an existing eligible frozen scene still wins on the card", () =>
  nativeAssetOrigin(() => {
    const versionId = "scene-v1";
    const object = {
      ...art,
      versions: [
        {
          versionId,
          manifest: {
            schemaVersion: 1,
            versionId,
            projectId: art.projectId,
            objectId: art.id,
            status: "captured",
            name: art.name,
            thumbnailPath: art.thumbnailPath,
            components: [],
            references: [],
            files: [
              {
                path: "art/demo.tscn",
                role: "source",
                bytes: 42,
                sha256: "a".repeat(64),
              },
            ],
          },
        },
      ],
    };
    const markup = renderToStaticMarkup(
      createElement(ObjectCatalogGrid, gridProps(object)),
    );
    assert.match(markup, /等待读取冻结场景缓存/);
    assert.doesNotMatch(markup, /beaver-asset\.localhost|<img/);
  }));

test("the frozen thumbnail uses the already verified current manifest", () =>
  nativeAssetOrigin(() => {
    const versionId = "scene-v1";
    const manifest = {
      schemaVersion: 1,
      versionId,
      projectId: art.projectId,
      objectId: art.id,
      status: "captured",
      name: art.name,
      components: [],
      references: [],
      files: [
        {
          path: "art/verified.blend",
          role: "source",
          bytes: 42,
          sha256: "a".repeat(64),
        },
      ],
    };
    let manifestReads = 0;
    const object = {
      ...art,
      thumbnailPath: null,
      versions: [
        {
          versionId,
          get manifest() {
            manifestReads++;
            return manifest;
          },
        },
      ],
    };
    const markup = renderToStaticMarkup(
      createElement(ObjectCatalogGrid, gridProps(object)),
    );
    assert.equal(manifestReads, 1);
    assert.match(markup, /等待读取冻结场景缓存/);
    assert.doesNotMatch(markup, /beaver-asset\.localhost|<img/);
  }));
