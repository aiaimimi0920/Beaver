import {
  Box3,
  BufferAttribute,
  Mesh,
  MeshStandardMaterial,
  Vector3,
  type Material,
  type Object3D,
} from "three";

const FIT_MARGIN = 0.94;
// A temporarily collapsed pane must not make the camera distance unbounded.
const MIN_ASPECT = 0.1;

/** Keep the default orbit unchanged unless its world bounds would be cropped. */
export function modelPreviewAutoOffset(
  size: Vector3,
  extent: number,
  aspect: number,
  fov: number,
  worldUp: Vector3,
) {
  const offset = new Vector3(extent, extent * 0.6, extent);
  if (!(aspect > 0 && aspect < 1 && extent > 0 && Number.isFinite(extent)))
    return offset;

  const tanY = Math.tan((Math.PI * fov) / 360);
  if (!(fov > 0 && fov < 180 && tanY > 0)) return offset;
  const tanX = tanY * Math.max(aspect, MIN_ASPECT);
  const outward = offset.clone().normalize();
  const right = new Vector3().crossVectors(worldUp, outward).normalize();
  const up = new Vector3().crossVectors(outward, right);
  const distance = offset.length();
  let minimum = distance;
  let padded = distance;
  const point = new Vector3();
  // For each corner: z is its offset toward camera. At distance D the
  // visible horizontal span is (D - z) × tanX (and likewise vertically).
  for (const x of [-size.x / 2, size.x / 2])
    for (const y of [-size.y / 2, size.y / 2])
      for (const z of [-size.z / 2, size.z / 2]) {
        point.set(x, y, z);
        const depth = point.dot(outward);
        const span = Math.max(
          Math.abs(point.dot(right)) / tanX,
          Math.abs(point.dot(up)) / tanY,
        );
        minimum = Math.max(minimum, depth + span);
        padded = Math.max(padded, depth + span / FIT_MARGIN);
      }
  // The margin only applies when the old default actually crops its bounds.
  if (minimum > distance && Number.isFinite(padded)) offset.setLength(padded);
  return offset;
}

function zeroMaskMaterial(material: Material) {
  return (
    material instanceof MeshStandardMaterial &&
    material.constructor === MeshStandardMaterial &&
    material.opacity === 0 &&
    !material.transparent &&
    material.alphaTest > 0 &&
    material.alphaTest <= 1 &&
    !material.alphaHash &&
    !material.alphaToCoverage &&
    !material.map &&
    !material.alphaMap &&
    !material.vertexColors
  );
}

const MAX_BASE_FRAMING_VERTICES = 200_000;

/** Three's glTF box spans all morph targets even when none contribute. */
function scanUndeformedBox(object: Object3D, remaining: number) {
  if (
    !(object instanceof Mesh) ||
    object.constructor !== Mesh ||
    object.children.length
  )
    return null;
  const geometry = object.geometry;
  const morphs = geometry.morphAttributes.position;
  const weights = object.morphTargetInfluences;
  if (
    !geometry.morphTargetsRelative ||
    !morphs?.length ||
    !weights ||
    weights.length !== morphs.length
  )
    return null;
  // Indexed access rejects unknown/sparse values as well as active weights.
  for (let i = 0; i < weights.length; i++) if (weights[i] !== 0) return null;
  const positions = geometry.getAttribute("position");
  if (
    !(positions instanceof BufferAttribute) ||
    !(positions.array instanceof Float32Array) ||
    positions.normalized ||
    positions.itemSize !== 3 ||
    !Number.isSafeInteger(positions.count) ||
    positions.count < 1 ||
    positions.count > remaining
  )
    return null;
  const bounds = new Box3()
    .setFromBufferAttribute(positions)
    .applyMatrix4(object.matrixWorld);
  const valid =
    !bounds.isEmpty() && [...bounds.min, ...bounds.max].every(Number.isFinite);
  return { bounds: valid ? bounds : null, count: positions.count };
}

/** Use visible base bounds only for known static glTF poses. */
export function modelPreviewGltfBounds(
  object: Object3D,
  sourceMaterials: unknown,
) {
  const all = new Box3().setFromObject(object);
  if (
    !Array.isArray(sourceMaterials) ||
    all.isEmpty() ||
    ![...all.min, ...all.max].every(Number.isFinite)
  )
    return all;

  // Leave nested and animated geometry on Three's normal bounding behavior.
  if ("geometry" in object) return all;
  const hasKnownZeroMask = sourceMaterials.some(
    (material) =>
      material?.alphaMode === "MASK" &&
      material.pbrMetallicRoughness?.baseColorFactor?.[3] === 0,
  );
  const retained = hasKnownZeroMask
    ? object.children.filter((node) => {
        if (
          !(node instanceof Mesh) ||
          node.constructor !== Mesh ||
          node.children.length !== 0
        )
          return true;
        const materials = Array.isArray(node.material)
          ? node.material
          : [node.material];
        return materials.length === 0 || !materials.every(zeroMaskMaterial);
      })
    : object.children;
  if (!retained.length) return all;

  let changes: Map<Object3D, Box3> | undefined;
  let remaining = MAX_BASE_FRAMING_VERTICES;
  for (const node of retained) {
    const scan = scanUndeformedBox(node, remaining);
    if (!scan) continue;
    remaining -= scan.count;
    if (scan.bounds) (changes ??= new Map()).set(node, scan.bounds);
  }
  if (!changes && retained.length === object.children.length) return all;

  const visible = new Box3();
  for (const node of retained) {
    const base = changes?.get(node);
    if (base) visible.union(base);
    else visible.expandByObject(node);
  }
  return visible.isEmpty() ? all : visible;
}
