import { parseObjectTaskSnapshot } from "../../shared/object-task-snapshot";
import type { ObjectTaskSnapshot } from "../../shared/object-tasks";

export type ObjectTaskQueryState =
  | { kind: "loading" }
  | { kind: "ready"; snapshot: ObjectTaskSnapshot }
  | { kind: "error"; message: string };
type Api = (method: string, input: unknown) => Promise<unknown>;

// Compare the validated JSON structure without serializing entire task histories.
function sameSnapshotValue(left: unknown, right: unknown): boolean {
  if (Object.is(left, right)) return true;
  if (Array.isArray(left) || Array.isArray(right))
    return (
      Array.isArray(left) &&
      Array.isArray(right) &&
      left.length === right.length &&
      left.every((item, index) => sameSnapshotValue(item, right[index]))
    );
  if (
    left === null ||
    right === null ||
    typeof left !== "object" ||
    typeof right !== "object"
  )
    return false;
  const a = left as Record<string, unknown>;
  const b = right as Record<string, unknown>;
  const keys = Object.keys(a);
  return (
    keys.length === Object.keys(b).length &&
    keys.every(
      (key) => Object.hasOwn(b, key) && sameSnapshotValue(a[key], b[key]),
    )
  );
}

export class ObjectTaskQuery {
  private state: ObjectTaskQueryState = { kind: "loading" };
  private generation = 0;
  private listeners = new Set<() => void>();

  constructor(
    readonly projectId: string,
    private readonly api: Api,
  ) {}

  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
  private set(state: ObjectTaskQueryState) {
    this.state = state;
    for (const listener of this.listeners) listener();
  }
  cancel = () => {
    this.generation++;
  };

  refresh = async (): Promise<void> => {
    const generation = ++this.generation;
    // Keep the manufacturing list, selection, and expanded stages mounted
    // until a newer snapshot or a real read error is ready to display.
    if (this.state.kind !== "ready") this.set({ kind: "loading" });
    try {
      const result = await this.api("objectTask.snapshot", {
        projectId: this.projectId,
      });
      if (generation !== this.generation) return;
      const snapshot = parseObjectTaskSnapshot(result, this.projectId);
      if (
        this.state.kind === "ready" &&
        sameSnapshotValue(this.state.snapshot, snapshot)
      )
        return;
      this.set({ kind: "ready", snapshot });
    } catch (error: unknown) {
      if (generation !== this.generation) return;
      this.set({
        kind: "error",
        message: error instanceof Error ? error.message : String(error),
      });
    }
  };
}
