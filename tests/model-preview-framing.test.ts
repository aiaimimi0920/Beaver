import assert from "node:assert/strict";
import test from "node:test";
import { Box3, PerspectiveCamera, Vector3 } from "three";
import { modelPreviewAutoOffset } from "../src/ui/model-preview-framing";
import { modelPreviewNearPlane } from "../src/ui/model-preview-paint";

const cube = new Vector3(3, 3, 3);
const yUp = new Vector3(0, 1, 0);
const defaultOffset = (extent: number) =>
  new Vector3(extent, extent * 0.6, extent);

function projectCorners(bounds: Box3, offset: Vector3, aspect: number) {
  const center = bounds.getCenter(new Vector3());
  const extent = bounds.getSize(new Vector3()).length();
  const camera = new PerspectiveCamera(
    45,
    aspect,
    modelPreviewNearPlane(extent),
    extent * 100 + 100,
  );
  camera.position.copy(center).add(offset);
  camera.lookAt(center);
  camera.updateMatrixWorld();
  const points = [];
  for (const x of [bounds.min.x, bounds.max.x])
    for (const y of [bounds.min.y, bounds.max.y])
      for (const z of [bounds.min.z, bounds.max.z])
        points.push(new Vector3(x, y, z).project(camera));
  return points;
}

test("a landscape or already-fitting portrait keeps the exact default pose", () => {
  const extent = cube.length();
  for (const aspect of [640 / 480, 436 / 620]) {
    assert.deepEqual(
      modelPreviewAutoOffset(cube, extent, aspect, 45, yUp).toArray(),
      defaultOffset(extent).toArray(),
    );
  }
});

test("a cropped portrait fits real projected corners without changing viewing direction or clip planes", () => {
  for (const [center, size, aspect] of [
    [new Vector3(), cube, 436 / 740],
    [new Vector3(13, -8, 6), new Vector3(2, 2, 11), 410 / 740],
    [
      new Vector3(0.024, -0.018, 0.041),
      new Vector3(0.001, 0.001, 0.001),
      436 / 740,
    ],
  ] as const) {
    const bounds = new Box3().setFromCenterAndSize(center, size);
    const extent = size.length();
    const oldOffset = defaultOffset(extent);
    const newOffset = modelPreviewAutoOffset(size, extent, aspect, 45, yUp);
    assert(
      projectCorners(bounds, oldOffset, aspect).some((p) => Math.abs(p.x) > 1),
      "the original starting pose must crop this fixture",
    );
    assert(newOffset.length() > oldOffset.length());
    assert(
      newOffset.clone().normalize().distanceTo(oldOffset.normalize()) < 1e-12,
    );
    for (const p of projectCorners(bounds, newOffset, aspect)) {
      assert(Math.abs(p.x) <= 0.940001 && Math.abs(p.y) <= 0.940001);
      assert(Math.abs(p.z) <= 1, "using the unchanged near and far planes");
    }
  }
});

test("invalid or transiently collapsed layout does not produce a runaway offset", () => {
  const extent = cube.length();
  for (const aspect of [0, NaN, Infinity]) {
    assert.deepEqual(
      modelPreviewAutoOffset(cube, extent, aspect, 45, yUp).toArray(),
      defaultOffset(extent).toArray(),
    );
  }
  const narrow = modelPreviewAutoOffset(cube, extent, 0.1, 45, yUp);
  assert.deepEqual(
    modelPreviewAutoOffset(cube, extent, 1e-9, 45, yUp).toArray(),
    narrow.toArray(),
  );
  assert(narrow.length() < extent * 20);
});
