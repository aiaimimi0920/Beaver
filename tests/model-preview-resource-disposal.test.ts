import assert from "node:assert/strict";
import test from "node:test";
import {
  BoxGeometry,
  Group,
  LineSegments,
  Mesh,
  MeshBasicMaterial,
  Texture,
} from "three";
import { disposeModelPreview } from "../src/ui/model-preview-resource-disposal";

test("closing a preview releases each exact shared resource once in first-encounter order", () => {
  const root = new Group();
  const shared = new BoxGeometry();
  const other = new BoxGeometry();
  const texture = new Texture();
  const unique = new Texture();
  const first = new MeshBasicMaterial({ map: texture });
  const second = new MeshBasicMaterial({ map: texture, alphaMap: unique });
  const events: string[] = [];
  for (const [resource, label] of [
    [shared, "shared geometry"],
    [other, "other geometry"],
    [texture, "shared image"],
    [unique, "unique image"],
    [first, "first material"],
    [second, "second material"],
  ] as const) {
    resource.addEventListener("dispose", () => events.push(label));
  }

  root.add(
    new Mesh(shared, first),
    new Mesh(shared, [first, second, second]),
    new Mesh(other, second),
  );
  disposeModelPreview(root);
  assert.deepEqual(events, [
    "shared geometry",
    "shared image",
    "first material",
    "unique image",
    "second material",
    "other geometry",
  ]);
});

test("each closed preview has its own disposal state and the existing mesh-only boundary", () => {
  const root = new Group();
  const geometry = new BoxGeometry();
  const ignoredGeometry = new BoxGeometry();
  const material = new MeshBasicMaterial();
  root.add(new Mesh(geometry, material), new Mesh(geometry, material));
  root.add(new LineSegments(ignoredGeometry, material));

  let count = 0;
  geometry.addEventListener("dispose", () => count++);
  ignoredGeometry.addEventListener("dispose", () =>
    assert.fail("non-mesh geometry must stay unaffected"),
  );
  disposeModelPreview(root);
  assert.equal(count, 1);

  const secondRoot = new Group().add(new Mesh(geometry, material));
  disposeModelPreview(secondRoot);
  assert.equal(count, 2);
});
