import {
  Mesh,
  Texture,
  type BufferGeometry,
  type Material,
  type Object3D,
} from "three";

/** Shared glTF instances can reference the same resources within one loaded root. */
export function disposeModelPreview(model: Object3D) {
  const geometries = new WeakSet<BufferGeometry>();
  const materials = new WeakSet<Material>();
  const textures = new WeakSet<Texture>();
  model.traverse((object) => {
    if (!(object instanceof Mesh)) return;
    if (!geometries.has(object.geometry)) {
      geometries.add(object.geometry);
      object.geometry.dispose();
    }
    for (const material of Array.isArray(object.material)
      ? object.material
      : [object.material]) {
      if (materials.has(material)) continue;
      materials.add(material);
      for (const value of Object.values(material)) {
        if (value instanceof Texture && !textures.has(value)) {
          textures.add(value);
          value.dispose();
        }
      }
      material.dispose();
    }
  });
}
