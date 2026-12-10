import {
  parseObjectCatalog,
  type ObjectCatalogRecord,
} from "../../shared/object-catalog";

type Read = (method: string, input: unknown) => Promise<unknown>;
type LinkState = {
  scope: string;
  projectId: string;
  targetId: string;
  requestedVersionId?: string;
  shownVersion?: { id: string; sequence: number };
  phase: "loading" | "ready" | "missing" | "error";
  object?: ObjectCatalogRecord;
  message?: string;
};

/** One explicit transient detail, independent of the current search results. */
export class ObjectCatalogLink {
  private state: LinkState | null = null;
  private generation = 0;
  private listeners = new Set<() => void>();
  private pending = new Map<string, Promise<unknown>>();

  constructor(private readonly read: Read) {}

  getSnapshot = () => this.state;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  private set(state: LinkState | null) {
    this.state = state;
    for (const listener of this.listeners) listener();
  }

  clear = () => {
    this.generation++;
    this.pending.clear();
    if (this.state) this.set(null);
  };

  private readOnce(scope: string, projectId: string, targetId: string) {
    const key = JSON.stringify([scope, projectId, targetId]);
    const existing = this.pending.get(key);
    if (existing) return existing;
    const response = this.read("object.get", { projectId, objectId: targetId });
    this.pending.set(key, response);
    const settled = () => {
      if (this.pending.get(key) === response) this.pending.delete(key);
    };
    void response.then(settled, settled);
    return response;
  }

  async open(
    scope: string,
    projectId: string,
    targetId: string,
    versionId?: string,
    known?: ObjectCatalogRecord,
  ) {
    const previous =
      this.state?.scope === scope && this.state.projectId === projectId
        ? this.state
        : null;
    if (
      previous?.targetId === targetId &&
      previous.phase === "loading" &&
      previous.requestedVersionId === versionId
    )
      return;
    const generation = ++this.generation;
    const intent = {
      scope,
      projectId,
      targetId,
      requestedVersionId: versionId,
      object: previous?.object,
      shownVersion: previous?.shownVersion,
    };
    if (!known) this.set({ ...intent, phase: "loading" });
    try {
      const raw = known ?? (await this.readOnce(scope, projectId, targetId));
      if (generation !== this.generation) return;
      if (raw === null) {
        this.set({
          ...intent,
          phase: "missing",
          message: `关联对象 ${targetId} 不存在于当前项目。`,
        });
        return;
      }
      const [object] = parseObjectCatalog([raw], projectId);
      if (!object || object.id !== targetId)
        throw Error("回复的对象身份与所选链接不符");
      this.set({
        ...intent,
        phase: "ready",
        object,
        shownVersion: versionId
          ? { id: versionId, sequence: generation }
          : undefined,
      });
    } catch (error: unknown) {
      if (generation !== this.generation) return;
      this.set({
        ...intent,
        phase: "error",
        message: `无法读取关联对象 ${targetId}：${error instanceof Error ? error.message : String(error)}`,
      });
    }
  }
}
