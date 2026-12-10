import {
  Box3,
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

/** Exclude only complete, constant-zero MASK leaves during static glTF framing. */
export function modelPreviewGltfBounds(
  object: Object3D,
  sourceMaterials: unknown,
) {
  const all = new Box3().setFromObject(object);
  if (
    !Array.isArray(sourceMaterials) ||
    !sourceMaterials.some(
      (material) =>
        material?.alphaMode === "MASK" &&
        material.pbrMetallicRoughness?.baseColorFactor?.[3] === 0,
    ) ||
    all.isEmpty() ||
    ![...all.min, ...all.max].every(Number.isFinite)
  )
    return all;

  // Top-level leaves can be left out without changing how Three derives
  // animation, mixed surfaces or parented children's world bounds.
  if ("geometry" in object) return all;
  const retained = object.children.filter((node) => {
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
  });
  if (!retained.length || retained.length === object.children.length)
    return all;

  const visible = new Box3();
  for (const node of retained) visible.expandByObject(node);
  return visible.isEmpty() ? all : visible;
}
