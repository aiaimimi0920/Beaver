import type { Run } from "../api";

export type DeliveryExportScope = {
  projectId: string;
  taskId: string;
  candidateId: string;
};

type ExportState =
  | { phase: "pending" }
  | { phase: "done"; path: string }
  | { phase: "error"; detail: string };

const scopeKey = ({ projectId, taskId, candidateId }: DeliveryExportScope) =>
  JSON.stringify([projectId, taskId, candidateId]);

export class DeliveryFileExports {
  private readonly entries = new Map<string, ExportState>();
  private readonly listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  snapshot(scope: DeliveryExportScope) {
    return this.entries.get(scopeKey(scope));
  }

  begin(scope: DeliveryExportScope) {
    if (!scope.projectId || !scope.taskId || !scope.candidateId) return;
    const key = scopeKey(scope);
    if (this.entries.get(key)?.phase === "pending") return;
    const ticket = { phase: "pending" } as const;
    this.entries.set(key, ticket);
    this.notify();
    const settle = (entry: ExportState) => {
      if (this.entries.get(key) !== ticket) return;
      this.entries.delete(key);
      this.entries.set(key, entry);
      const finished = [...this.entries].filter(
        ([, item]) => item.phase !== "pending",
      );
      for (const [expired] of finished.slice(
        0,
        Math.max(0, finished.length - 16),
      ))
        this.entries.delete(expired);
      this.notify();
    };
    return {
      success: (path: string) => settle({ phase: "done", path }),
      failure: (detail: string) => settle({ phase: "error", detail }),
    };
  }

  private notify() {
    for (const listener of this.listeners) listener();
  }
}

// An AssetTaskWindow's stable Run owns these small receipts, not the
// candidate subpanel that is regularly unmounted while changing tabs.
const owners = new WeakMap<Run, DeliveryFileExports>();
export function deliveryExportsFor(owner: Run) {
  let exports = owners.get(owner);
  if (!exports) {
    exports = new DeliveryFileExports();
    owners.set(owner, exports);
  }
  return exports;
}

export function verifiedExportPath(raw: unknown) {
  if (
    !raw ||
    typeof raw !== "object" ||
    !("path" in raw) ||
    typeof raw.path !== "string" ||
    !raw.path.trim() ||
    raw.path.includes("\0")
  )
    throw new Error("未获得有效的导出路径");
  return raw.path;
}
