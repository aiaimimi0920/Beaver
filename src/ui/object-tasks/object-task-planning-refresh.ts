import { workspaceNotifications } from "./object-task-workspace-notifications";

type Options = {
  projectId: string;
  status: "running" | "awaitingInput";
  subscribe?: (projectId: string, notify: () => void) => Promise<() => void>;
  every: (notify: () => void, milliseconds: number) => () => void;
  canRead: () => boolean;
  read: () => Promise<void>;
};

/** Events invalidate the draft view; only a scoped read can supply its state. */
export function watchPlanningState({
  projectId,
  status,
  subscribe,
  every,
  canRead,
  read,
}: Options) {
  let closed = false;
  let unsubscribe: (() => void) | undefined;
  const changes = workspaceNotifications(
    () => !closed && canRead(),
    async () => {
      try {
        await read();
        return true;
      } catch {
        // A failed read must not stop watching; the panel reports its error.
        return false;
      }
    },
  );
  const invalidate = () => {
    if (!closed) void changes.notified();
  };
  // Old bridges and failed/delayed listener installation keep the old cadence.
  let stopTimer = every(invalidate, 1200);
  if (subscribe) {
    void (async () => {
      let detach: (() => void) | undefined;
      try {
        detach = await subscribe(projectId, invalidate);
      } catch {
        return; // The original polling timer is still active.
      }
      if (typeof detach !== "function") return;
      if (closed) {
        detach();
        return;
      }
      unsubscribe = detach;
      stopTimer();
      stopTimer = every(invalidate, status === "running" ? 8000 : 15000);
      // An event may have occurred while the listener was being installed.
      invalidate();
    })();
  }
  return {
    invalidate,
    settled: changes.stateChanged,
    close: () => {
      if (closed) return;
      closed = true;
      changes.cancel();
      stopTimer();
      unsubscribe?.();
    },
  };
}
