import type { AssetAnnotation } from "../../shared/asset-task";

export function shouldCommitReferenceAnnotation(
  mark: AssetAnnotation,
  width: number,
  height: number,
): boolean {
  const [from, to] = mark.points;
  if (!from || !to) return false;
  // A single deliberate dab is rendered as a zero-length brush segment.
  if (mark.kind === "brush") return true;
  // Match the source-pixel mapping of the native frozen-evidence painter.
  const pixel = (value: number, size: number) => Math.trunc(value * (size - 1));
  const x = pixel(from[0], width) !== pixel(to[0], width);
  const y = pixel(from[1], height) !== pixel(to[1], height);
  return mark.kind === "box" ? x && y : x || y;
}
