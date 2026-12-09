import { z } from "zod";

const versionTargetSchema = z
  .object({
    projectId: z.string(),
    objectId: z.string(),
    versionId: z.string(),
    path: z.string(),
    sha256: z.string(),
  })
  .strict();
export const targetSchema = z.union([
  versionTargetSchema,
  z
    .object({
      projectId: z.string(),
      runId: z.string(),
      attemptId: z.string(),
      checkpoint: z.enum(["input", "output"]),
      path: z.string(),
      sha256: z.string(),
    })
    .strict(),
]);
export type PreviewResolution = "540p" | "720p" | "1080p";
export type SceneTarget = z.infer<typeof targetSchema>;
type PreviewKind = "godot" | "blender" | "static-model";
const staticModelConfig = "gltf-static-v1";
const isSha256 = (value: string) =>
  value.length === 64 && /^[a-f0-9]+$/.test(value);

export function scenePreviewKind(path: string): PreviewKind | null {
  if (path.endsWith(".tscn") || path.endsWith(".scn")) return "godot";
  if (path.endsWith(".blend")) return "blender";
  const file = path.slice(path.lastIndexOf("/") + 1);
  const dot = file.lastIndexOf(".");
  const extension = dot > 0 ? file.slice(dot + 1).toLowerCase() : "";
  return extension === "glb" || extension === "gltf" ? "static-model" : null;
}

export function scenePreviewLabel(path: string): string | null {
  switch (scenePreviewKind(path)) {
    case "static-model":
      return "静态模型预览";
    case "godot":
      return "Godot 场景预览";
    case "blender":
      return "Blender 三维预览";
    default:
      return null;
  }
}
const resultSchema = z.object({
  target: targetSchema,
  resolution: z
    .object({
      width: z.number().int().positive(),
      height: z.number().int().positive(),
    })
    .optional(),
  sourceDigest: z.string(),
  projectConfig: z.string(),
  integrityError: z.string().nullable(),
  run: z.object({
    id: z.string(),
    projectId: z.string(),
    kind: z.literal("objectPreview"),
    status: z.string(),
    phase: z.string(),
    error: z.string().nullable(),
    engineVersion: z.string(),
    runnerVersion: z.string(),
    snapshotId: z.string(),
    createdAt: z.string(),
    finishedAt: z.string().nullable(),
    evidence: z.array(
      z.object({ id: z.string(), kind: z.string(), sha256: z.string() }),
    ),
  }),
});
export type SceneResult = z.infer<typeof resultSchema>;
type Call = (method: string, input: unknown) => Promise<unknown>;
export class ObjectScenePreview {
  private state: {
    result: SceneResult | null;
    busy: boolean;
    error: string;
    renderError: string;
    resolution: PreviewResolution;
    retryPending: boolean;
  } = {
    resolution: "540p",
    retryPending: false,
    result: null,
    busy: false,
    error: "",
    renderError: "",
  };
  private listeners = new Set<() => void>();
  private generation = 0;
  private reading = false;
  private refreshAgain = false;
  private closed = false;
  private requestId: string | null = null;
  readonly target: SceneTarget;
  readonly kind: PreviewKind | null;
  constructor(
    target: SceneTarget,
    private call: Call,
  ) {
    this.target = Object.freeze({ ...target });
    this.kind = scenePreviewKind(target.path);
  }
  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
  private update(value: Partial<typeof this.state>) {
    if (this.closed) return;
    this.state = { ...this.state, ...value };
    this.listeners.forEach((listener) => listener());
  }
  private get method() {
    return "attemptId" in this.target
      ? "object.attemptScenePreview"
      : "object.scenePreview";
  }
  private canRequest() {
    if (!this.kind) {
      this.update({ error: "该文件不支持冻结预览" });
      return false;
    }
    if (this.kind === "static-model" && !isSha256(this.target.sha256)) {
      this.update({ error: "冻结模型 SHA-256 无效" });
      return false;
    }
    return true;
  }
  private validateResult(result: SceneResult) {
    if (
      Object.keys(result.target).length !== Object.keys(this.target).length ||
      Object.entries(this.target).some(
        ([key, value]) => Reflect.get(result.target, key) !== value,
      )
    )
      throw new Error("预览结果属于其他版本或尝试");
    if (result.run.projectId !== this.target.projectId)
      throw new Error("预览结果属于其他项目");
    const staticModel = this.kind === "static-model";
    if ((result.projectConfig === staticModelConfig) !== staticModel)
      throw new Error("冻结预览模式不匹配");
    if (!staticModel) return;
    if (!isSha256(result.sourceDigest)) throw new Error("冻结模型来源摘要无效");
    if (result.run.status === "completed" && !result.integrityError) {
      const image = result.run.evidence.find((item) => item.kind === "image");
      if (!image || !isSha256(image.sha256))
        throw new Error("静态模型预览图像摘要无效");
    }
  }
  refresh = () => this.read(true);

  // A passive poll must not leave a queued read after its view is hidden.
  refreshIfIdle = () => this.read(false);

  private async read(queueIfReading: boolean) {
    if (this.closed || this.state.busy || !this.canRequest()) return;
    if (this.reading) {
      if (queueIfReading) this.refreshAgain = true;
      return;
    }
    this.reading = true;
    const generation = this.generation;
    let received = false;
    try {
      const raw = await this.call(this.method + ".get", this.target);
      received = true;
      const result = raw === null ? null : resultSchema.parse(raw);
      if (result) this.validateResult(result);
      if (generation === this.generation) this.update({ result, error: "" });
    } catch (error) {
      if (generation === this.generation)
        this.update({
          ...(received && this.kind === "static-model" ? { result: null } : {}),
          error: String(error),
        });
    } finally {
      this.reading = false;
      if (this.refreshAgain) {
        this.refreshAgain = false;
        void this.refresh();
      }
    }
  }
  setResolution = (resolution: PreviewResolution) => {
    if (
      this.closed ||
      this.state.busy ||
      this.requestId ||
      ["queued", "running"].includes(this.state.result?.run.status ?? "")
    )
      return;
    this.update({ resolution });
  };
  render = async () => {
    if (this.closed || this.state.busy || !this.canRequest()) return;
    this.generation++;
    this.requestId ??= crypto.randomUUID();
    this.update({
      busy: true,
      error: "",
      renderError: "",
      ...(this.kind === "static-model" ? { result: null } : {}),
    });
    try {
      await this.call(this.method + ".run", {
        projectId: this.target.projectId,
        target: this.target,
        requestId: this.requestId,
        resolution: this.state.resolution,
      });
      this.requestId = null;
      this.update({ busy: false, retryPending: false, renderError: "" });
      await this.refresh();
    } catch (error) {
      const reason = String(error);
      this.update({
        busy: false,
        retryPending: this.requestId !== null,
        error: reason,
        // Refreshing an existing receipt cannot resolve an uncertain render write.
        renderError: this.requestId === null ? "" : reason,
      });
    }
  };
  cancel = async () => {
    const run = this.state.result?.run;
    if (!run || this.closed || this.state.busy) return;
    this.generation++;
    this.update({ busy: true, error: "" });
    try {
      await this.call("validation.run.cancel", {
        projectId: this.target.projectId,
        runId: run.id,
        requestId: crypto.randomUUID(),
      });
      this.update({ busy: false });
      await this.refresh();
    } catch (error) {
      this.update({ busy: false, error: String(error) });
    }
  };
  close = () => {
    this.closed = true;
    this.generation++;
    this.listeners.clear();
  };
}
