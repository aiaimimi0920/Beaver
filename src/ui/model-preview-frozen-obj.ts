import { Mesh, Vector3, type BufferGeometry, type Group } from "three";
import { OBJLoader } from "three/examples/jsm/loaders/OBJLoader.js";
import { disposeModelPreview } from "./model-preview-resource-disposal";

export const FROZEN_OBJ_PREVIEW_BYTES = 512_000;
const FROZEN_OBJ_TRIANGLES = 50_000;
const FROZEN_OBJ_DRAW_GROUPS = 512;

// The frozen receipt supplies the complete, already verified UTF-8 source.
// Parse it without an asset URL, MTL loader, or texture/material sidecars.
export function parseFrozenObjPreview(source: string) {
  if (
    source.length > FROZEN_OBJ_PREVIEW_BYTES ||
    new TextEncoder().encode(source).byteLength > FROZEN_OBJ_PREVIEW_BYTES
  )
    throw new Error("冻结 OBJ 超过 500 KiB 网格预览上限。");

  let group: Group;
  try {
    group = new OBJLoader().parse(source);
  } catch {
    throw new Error("无法解析冻结 OBJ 网格。");
  }
  const invalid = () => new Error("冻结 OBJ 不包含可预览的有效三角网格。");
  const origin = new Vector3();
  const edgeA = new Vector3();
  const edgeB = new Vector3();
  let triangles = 0;
  let drawGroups = 0;
  let hasSurface = false;
  try {
    for (const child of group.children) {
      if (!(child instanceof Mesh)) throw invalid();
      const geometry: BufferGeometry = child.geometry;
      const position = geometry.getAttribute("position");
      if (
        geometry.index ||
        !position ||
        !position.count ||
        position.count % 3 !== 0
      )
        throw invalid();
      triangles += position.count / 3;
      drawGroups += Math.max(1, geometry.groups.length);
      if (triangles > FROZEN_OBJ_TRIANGLES)
        throw new Error("冻结 OBJ 超过 50,000 个三角形的网格预览上限。");
      if (drawGroups > FROZEN_OBJ_DRAW_GROUPS)
        throw new Error("冻结 OBJ 超过 512 个绘制分组的网格预览上限。");
      if (
        Object.values(geometry.attributes).some(
          (attribute) => attribute && !attribute.array.every(Number.isFinite),
        )
      )
        throw invalid();
      for (let i = 0; i < position.count && !hasSurface; i += 3) {
        origin.fromBufferAttribute(position, i);
        edgeA.fromBufferAttribute(position, i + 1).sub(origin);
        edgeB.fromBufferAttribute(position, i + 2).sub(origin);
        hasSurface = edgeA.cross(edgeB).lengthSq() > 0;
      }
    }
    if (!hasSurface) throw invalid();
    return group;
  } catch (error) {
    disposeModelPreview(group);
    throw error;
  }
}
