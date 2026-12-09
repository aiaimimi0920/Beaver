import { Vector3 } from "three";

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
