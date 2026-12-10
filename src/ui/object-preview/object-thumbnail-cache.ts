import {
  readFrozenObjectVersion,
  type ObjectCatalogRecord,
} from "../../shared/object-catalog";
import {
  ObjectScenePreview,
  scenePreviewKind,
  type SceneResult,
  type SceneTarget,
} from "./object-scene-preview";

export function catalogSceneTarget(
  object: ObjectCatalogRecord,
): SceneTarget | null {
  const version = object.versions.at(-1);
  if (!version) return null;
  const manifest = readFrozenObjectVersion(object, version);
  if (!manifest) return null;
  let preview = manifest.files.find(
    (file) => scenePreviewKind(file.path) === "godot",
  );
  if (!preview && !object.thumbnailPath && !manifest.thumbnailPath) {
    const scenes = manifest.files.filter((file) =>
      /\.(tscn|scn|blend)$/i.test(file.path),
    );
    const blender = scenes.length === 1 ? scenes[0] : undefined;
    if (
      blender?.bytes &&
      scenePreviewKind(blender.path) === "blender" &&
      !manifest.files.some(
        (file) => scenePreviewKind(file.path) === "static-model",
      )
    ) {
      preview = blender;
    }
  }
  // Existing scene and explicit cover choices win. Without a primary scene,
  // a single model in this frozen manifest is an unambiguous cache target.
  if (
    !preview &&
    !object.thumbnailPath &&
    !manifest.thumbnailPath &&
    !manifest.files.some((file) => /\.(tscn|scn|blend)$/i.test(file.path))
  ) {
    const models = manifest.files.filter(
      (file) => scenePreviewKind(file.path) === "static-model",
    );
    const model = models.length === 1 ? models[0] : undefined;
    if (model?.bytes) preview = model;
  }
  if (!preview) return null;
  return {
    projectId: object.projectId,
    objectId: object.id,
    versionId: version.versionId,
    path: preview.path,
    sha256: preview.sha256,
  };
}

type Call = (method: string, input: unknown) => Promise<unknown>;
export const deferredThumbnail = Symbol("catalog thumbnail deferred");
type Thumbnail = {
  result: SceneResult;
  image: SceneResult["run"]["evidence"][number];
};
let active = 0;
const waiting: (() => void)[] = [];
async function slot<T>(work: () => Promise<T>): Promise<T> {
  if (active >= 3) await new Promise<void>((resolve) => waiting.push(resolve));
  else active++;
  try {
    return await work();
  } finally {
    const next = waiting.shift();
    if (next) next();
    else active--;
  }
}

// Read-only: list browsing never requests a capture or owns the render lifetime.
export function readCatalogThumbnail(
  target: SceneTarget,
  call: Call,
  signal: AbortSignal,
): Promise<Thumbnail | null>;
export function readCatalogThumbnail(
  target: SceneTarget,
  call: Call,
  signal: AbortSignal,
  eligible: () => boolean,
): Promise<Thumbnail | null | typeof deferredThumbnail>;
export async function readCatalogThumbnail(
  target: SceneTarget,
  call: Call,
  signal: AbortSignal,
  eligible: () => boolean = () => true,
): Promise<Thumbnail | null | typeof deferredThumbnail> {
  return slot(async () => {
    if (signal.aborted) return null;
    if (!eligible()) return deferredThumbnail;
    const session = new ObjectScenePreview(target, call);
    const close = () => session.close();
    signal.addEventListener("abort", close, { once: true });
    try {
      await session.refresh();
      if (signal.aborted) return null;
      const { result, error } = session.getSnapshot();
      if (error) throw new Error(error);
      if (!result || result.run.status !== "completed") return null;
      if (result.integrityError) throw new Error(result.integrityError);
      if (
        scenePreviewKind(target.path) === "blender" &&
        result.projectConfig !== "blender-frozen-v1"
      )
        throw new Error("冻结 Blender 缓存模式不匹配");
      const image = result.run.evidence.find((item) => item.kind === "image");
      if (!image) throw new Error("已完成预览缺少图像");
      return { result, image };
    } finally {
      signal.removeEventListener("abort", close);
      session.close();
    }
  });
}
