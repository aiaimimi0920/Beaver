import { Mesh, MeshPhongMaterial, SRGBColorSpace, type Object3D } from "three";

type Diffuse = readonly [number, number, number];
type Material = {
  diffuse?: Diffuse;
  emissive?: Diffuse;
  usable: boolean;
  opacity?: number;
  opacityKey?: string;
};
const number = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i;
const harmless = new Set(["Ka", "Ks", "Ns", "Ni", "illum"]);

export function listedObjMtl(
  objectPath: string,
  libraries: unknown,
  visiblePaths: readonly string[],
) {
  if (!Array.isArray(libraries) || libraries.length !== 1) return;
  const leaf = libraries[0];
  if (
    typeof leaf !== "string" ||
    leaf.length > 260 ||
    leaf.trim() !== leaf ||
    !/\.mtl$/i.test(leaf) ||
    /[/\\:"'<>|*?#%\u0000-\u001f]/.test(leaf)
  )
    return;
  const objectParts = objectPath.split("/");
  if (
    !/\.obj$/i.test(objectPath) ||
    /[\\:\u0000-\u001f]/.test(objectPath) ||
    objectParts.some((part) => !part || part === "." || part === "..")
  )
    return;
  const parent = objectPath.slice(0, objectPath.lastIndexOf("/") + 1);
  const exact = parent + leaf;
  if (visiblePaths.filter((path) => path === exact).length === 1) return exact;
}

function rgb(value: string): Diffuse | undefined {
  const fields = value.split(/\s+/);
  if (fields.length !== 3 || !fields.every((field) => number.test(field)))
    return;
  const parsed = fields.map(Number);
  if (
    parsed.some(
      (channel) => !Number.isFinite(channel) || channel < 0 || channel > 1,
    )
  )
    return;
  return [parsed[0]!, parsed[1]!, parsed[2]!];
}

function emits(color: Diffuse | undefined) {
  return color?.some((channel) => channel !== 0) === true;
}

function readEmissive(material: Material, value: string) {
  const emissive = rgb(value);
  if (
    !emissive ||
    (material.emissive && (emits(material.emissive) || emits(emissive)))
  )
    return false;
  material.emissive = emissive;
  return true;
}

function readOpacity(material: Material, key: string, args: string) {
  if (!number.test(args)) return false;
  const scalar = Number(args);
  if (!Number.isFinite(scalar) || scalar < 0 || scalar > 1) return false;
  const alpha = key === "d" ? scalar : 1 - scalar;
  // Existing fully-opaque d/Tr declarations can coexist. Do not guess when
  // an authored translucent value is duplicated or claims two conventions.
  if (material.opacityKey && (material.opacity !== 1 || alpha !== 1))
    return false;
  material.opacity = alpha;
  material.opacityKey = key;
  return true;
}

function diffusePalette(text: string): Map<string, Material> | undefined {
  if (text.length > 512_000) return;
  const records = new Map<string, Material>();
  let current: Material | undefined;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.split("#", 1)[0]!.trim();
    if (!line) continue;
    const match = /^(\S+)(?:\s+(.*))?$/.exec(line);
    if (!match) return;
    const key = match[1]!;
    const args = match[2]?.trim() ?? "";
    if (key === "newmtl") {
      if (!args || records.has(args) || records.size >= 256) return;
      current = { usable: true };
      records.set(args, current);
    } else if (current) {
      if (key === "Kd") {
        if (current.diffuse) current.usable = false; // Ambiguous duplicate color.
        current.diffuse = rgb(args);
        if (!current.diffuse) current.usable = false;
      } else if (key === "d" || key === "Tr") {
        if (!readOpacity(current, key, args)) current.usable = false;
      } else if (key === "Ke") {
        if (!readEmissive(current, args)) current.usable = false;
      } else if (!harmless.has(key)) {
        current.usable = false;
      }
    } else {
      return;
    }
  }
  return records;
}

/** Apply only a fully known, untextured color palette to existing materials. */
export function applyObjDiffuse(model: Object3D, text: string) {
  const palette = diffusePalette(text);
  if (!palette) return;
  let complete = true;
  const updates = new Map<MeshPhongMaterial, Material & { diffuse: Diffuse }>();
  model.traverse((node) => {
    if (!(node instanceof Mesh)) return;
    for (const material of Array.isArray(node.material)
      ? node.material
      : [node.material]) {
      const color = palette.get(material.name);
      if (
        !(material instanceof MeshPhongMaterial) ||
        material.vertexColors ||
        !color?.usable ||
        !color.diffuse
      ) {
        complete = false;
      } else {
        updates.set(material, { ...color, diffuse: color.diffuse });
      }
    }
  });
  if (!complete || updates.size === 0) return;
  const original = Array.from(updates, ([material, state]) => ({
    material,
    color: material.color.clone(),
    emissive: emits(state.emissive) ? material.emissive.clone() : undefined,
    opacity: material.opacity,
    transparent: material.transparent,
    depthWrite: material.depthWrite,
  }));
  for (const [material, state] of updates) {
    material.color.setRGB(...state.diffuse, SRGBColorSpace);
    if (state.emissive && emits(state.emissive))
      material.emissive.setRGB(...state.emissive, SRGBColorSpace);
    if ((state.opacity ?? 1) < 1) {
      material.opacity = state.opacity!;
      material.transparent = true;
      material.depthWrite = false;
      material.needsUpdate = true;
    }
  }
  return () => {
    for (const {
      material,
      color,
      emissive,
      opacity,
      transparent,
      depthWrite,
    } of original) {
      material.color.copy(color);
      if (emissive) material.emissive.copy(emissive);
      if (
        material.opacity !== opacity ||
        material.transparent !== transparent ||
        material.depthWrite !== depthWrite
      ) {
        material.opacity = opacity;
        material.transparent = transparent;
        material.depthWrite = depthWrite;
        material.needsUpdate = true;
      }
    }
  };
}
