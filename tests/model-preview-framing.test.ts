import assert from "node:assert/strict";
import test from "node:test";
import {
  Bone,
  Box3,
  BoxGeometry,
  BufferGeometry,
  Float32BufferAttribute,
  Group,
  InstancedMesh,
  Mesh,
  MeshStandardMaterial,
  PerspectiveCamera,
  Skeleton,
  SkinnedMesh,
  Texture,
  Uint16BufferAttribute,
  Vector3,
} from "three";
import {
  modelPreviewAutoOffset,
  modelPreviewGltfBounds,
} from "../src/ui/model-preview-framing";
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

const zeroAlphaSource = [
  {
    alphaMode: "MASK",
    pbrMetallicRoughness: { baseColorFactor: [1, 1, 1, 0] },
  },
];

function framingScene() {
  const root = new Group();
  root.position.set(3, -4, 7);
  root.rotation.y = 0.35;
  const shape = new BoxGeometry(2, 3, 4);
  const visible = new Mesh(shape, new MeshStandardMaterial());
  const mask = new MeshStandardMaterial({ opacity: 0, alphaTest: 0.5 });
  const helper = new Mesh(shape, mask);
  helper.position.set(160, -95, 65);
  root.add(visible, helper);
  return { root, visible, helper, mask };
}

test("a whole static zero-alpha MASK leaf does not spoil the visible glTF framing", () => {
  const { root, visible, helper, mask } = framingScene();
  const unfiltered = new Box3().setFromObject(root);
  const onlySubject = new Box3().setFromObject(visible);
  assert(unfiltered.getSize(new Vector3()).length() > 100);
  assert.deepEqual(modelPreviewGltfBounds(root, zeroAlphaSource), onlySubject);
  assert.equal(helper.parent, root);
  assert.equal(helper.material, mask);
  assert.equal(helper.visible, true);
  assert.deepEqual(new Box3().setFromObject(root), unfiltered);
});

test("unknown, partial, mixed or hierarchical materials keep the exact prior GLTF bounds", () => {
  for (const build of [
    () => {
      const { root } = framingScene();
      return { root, hint: undefined };
    },
    () => {
      const { root, mask } = framingScene();
      mask.opacity = 0.25;
      return { root, hint: zeroAlphaSource };
    },
    () => {
      const { root, mask } = framingScene();
      mask.alphaTest = 0;
      return { root, hint: zeroAlphaSource };
    },
    () => {
      const { root, mask } = framingScene();
      mask.map = new Texture();
      return { root, hint: zeroAlphaSource };
    },
    () => {
      const { root, helper } = framingScene();
      helper.add(new Mesh(new BoxGeometry(), new MeshStandardMaterial()));
      return { root, hint: zeroAlphaSource };
    },
    () => {
      const { root, visible } = framingScene();
      root.remove(visible);
      return { root, hint: zeroAlphaSource };
    },
    () => {
      const { root, helper, mask } = framingScene();
      root.remove(helper);
      const mixed = new Mesh(helper.geometry, [
        mask,
        new MeshStandardMaterial(),
      ]);
      mixed.position.copy(helper.position);
      root.add(mixed);
      return { root, hint: zeroAlphaSource };
    },
  ]) {
    const { root, hint } = build();
    assert.deepEqual(
      modelPreviewGltfBounds(root, hint),
      new Box3().setFromObject(root),
    );
  }
});

function morphPreviewMesh(count = 4) {
  const positions = new Float32Array(count * 3);
  const offsets = new Float32Array(positions.length);
  for (let i = 0; i < count; i++) {
    positions.set([i % 2, i % 3, i % 4], i * 3);
    offsets.set([120, 18, -14], i * 3);
  }
  const geometry = new BufferGeometry();
  const position = new Float32BufferAttribute(positions, 3);
  geometry.setAttribute("position", position);
  geometry.morphAttributes.position = [new Float32BufferAttribute(offsets, 3)];
  geometry.morphTargetsRelative = true;
  geometry.computeBoundingBox();
  const material = new MeshStandardMaterial();
  const mesh = new Mesh(geometry, material);
  const clean = new Mesh(
    new BufferGeometry().setAttribute("position", position),
    material,
  );
  return { mesh, clean, geometry, material };
}

test("zero-weight relative positions match the ordinary GLTF pose under signed scale and rotation", () => {
  const { mesh, clean, geometry, material } = morphPreviewMesh();
  const parent = new Group();
  parent.rotation.x = 0.4;
  parent.position.set(-6, 4, 1);
  parent.scale.set(1, -1.5, 0.6);
  mesh.position.set(4, 2, -3);
  mesh.rotation.y = 0.81;
  mesh.scale.set(-1.5, 0.7, 1.4);
  parent.add(mesh);
  const control = new Group();
  control.position.copy(parent.position);
  control.rotation.copy(parent.rotation);
  control.scale.copy(parent.scale);
  clean.position.copy(mesh.position);
  clean.rotation.copy(mesh.rotation);
  clean.scale.copy(mesh.scale);
  control.add(clean);
  const withoutMorph = new Box3().setFromObject(control);
  const original = new Box3().setFromObject(parent);
  const storedBox = geometry.boundingBox!.clone();
  const positions = Array.from(geometry.getAttribute("position").array);
  assert(original.getSize(new Vector3()).length() > 100);
  assert.deepEqual(modelPreviewGltfBounds(parent, []), withoutMorph);
  assert.deepEqual(new Box3().setFromObject(parent), original);
  assert.deepEqual(geometry.boundingBox, storedBox);
  assert.deepEqual(
    Array.from(geometry.getAttribute("position").array),
    positions,
  );
  assert.deepEqual(mesh.morphTargetInfluences, [0]);
  assert.equal(mesh.material, material);
});

test("active, absolute, unknown, nested and instanced morphs retain prior GLTF bounds", () => {
  for (const weight of [0.25, -0.25, NaN, undefined]) {
    const { mesh } = morphPreviewMesh();
    if (weight === undefined) delete mesh.morphTargetInfluences![0];
    else mesh.morphTargetInfluences![0] = weight;
    const root = new Group().add(mesh);
    assert.deepEqual(
      modelPreviewGltfBounds(root, []),
      new Box3().setFromObject(root),
    );
  }

  const { mesh, geometry, material } = morphPreviewMesh();
  const parent = new Group().add(mesh);
  assert.deepEqual(
    modelPreviewGltfBounds(parent, undefined),
    new Box3().setFromObject(parent),
  );
  geometry.morphTargetsRelative = false;
  assert.deepEqual(
    modelPreviewGltfBounds(parent, []),
    new Box3().setFromObject(parent),
  );
  geometry.morphTargetsRelative = true;
  const nested = new Group().add(parent);
  assert.deepEqual(
    modelPreviewGltfBounds(nested, []),
    new Box3().setFromObject(nested),
  );
  const instanced = new Group().add(new InstancedMesh(geometry, material, 1));
  assert.deepEqual(
    modelPreviewGltfBounds(instanced, []),
    new Box3().setFromObject(instanced),
  );
});

test("the base-position scan is bounded cumulatively and keeps unscanned geometry in view", () => {
  const { mesh, clean } = morphPreviewMesh(100_001);
  const other = morphPreviewMesh(99_999);
  const control = new Group().add(clean, other.clean);
  assert.deepEqual(
    modelPreviewGltfBounds(new Group().add(mesh, other.mesh), []),
    new Box3().setFromObject(control),
  );
  const oneOver = morphPreviewMesh(100_000);
  const fallback = new Group().add(mesh, oneOver.mesh);
  assert.deepEqual(
    modelPreviewGltfBounds(fallback, []),
    new Box3()
      .setFromObject(clean)
      .union(new Box3().setFromObject(oneOver.mesh)),
  );
  const singleHuge = new Group().add(morphPreviewMesh(200_001).mesh);
  assert.deepEqual(
    modelPreviewGltfBounds(singleHuge, []),
    new Box3().setFromObject(singleHuge),
  );
});

test("bone-deformed and unavailable position bounds do not get guessed", () => {
  const { geometry, material, clean } = morphPreviewMesh();
  geometry.setAttribute(
    "skinIndex",
    new Uint16BufferAttribute(new Uint16Array(16), 4),
  );
  const weights = new Float32Array(16);
  for (let i = 0; i < weights.length; i += 4) weights[i] = 1;
  geometry.setAttribute("skinWeight", new Float32BufferAttribute(weights, 4));
  const bone = new Bone();
  const skinned = new SkinnedMesh(geometry, material);
  skinned.add(bone);
  skinned.bind(new Skeleton([bone]));
  bone.position.x = 90;
  const root = new Group().add(skinned);
  root.updateMatrixWorld(true);
  const original = new Box3().setFromObject(root);
  assert(original.min.x > new Box3().setFromObject(clean).max.x);
  assert.deepEqual(modelPreviewGltfBounds(root, []), original);

  const invalid = morphPreviewMesh(4);
  // Preserve Three's cached finite bound if the raw pose cannot yield one.
  invalid.geometry.getAttribute("position").setX(0, NaN);
  const exactLimit = morphPreviewMesh(200_000);
  const both = new Group().add(invalid.mesh, exactLimit.mesh);
  const fallback = new Box3().setFromObject(both);
  assert.deepEqual(modelPreviewGltfBounds(both, []), fallback);
  const alone = new Group().add(exactLimit.mesh);
  assert.deepEqual(
    modelPreviewGltfBounds(alone, []),
    new Box3().setFromObject(exactLimit.clean),
  );
});
