import { useEffect, useMemo, useRef, useState } from "react";
import type { AssetWindowState } from "../../shared/asset-task";
import { call, type Run } from "../api";
import { useNotify } from "../Notifications";
import { errorMessage, type NotificationInput } from "../notification-state";
import { sameObjectTaskContent } from "../object-tasks/object-task-content";

export function reconcileAssetWindowState(
  current: AssetWindowState | null,
  incoming: AssetWindowState,
): AssetWindowState {
  // The native bridge returns a new JSON object on every read. Revision alone
  // cannot identify changing work, dialogue, stage evidence or project fields.
  return current && sameObjectTaskContent(current, incoming)
    ? current
    : incoming;
}

export function createAssetActionRunner(
  refresh: () => Promise<void>,
  notify: (input: NotificationInput) => void,
): Run {
  return async (work, message, mode) => {
    try {
      await work();
      if (mode !== "read-only") await refresh();
      if (message) notify({ tone: "success", text: message });
    } catch (failure) {
      notify({ tone: "error", text: errorMessage(failure) });
    }
  };
}

export function useAssetState(id: string) {
  const [state, setState] = useState<AssetWindowState | null>(null);
  const [error, setError] = useState("");
  const refreshRef = useRef<() => Promise<void>>(async () => {});
  const notify = useNotify();
  useEffect(() => {
    let disposed = false;
    let fetching = false;
    let pending = false;
    const refresh = async () => {
      if (fetching) {
        pending = true;
        return;
      }
      fetching = true;
      try {
        do {
          pending = false;
          const next = await call<AssetWindowState>("assetTask.state", { id });
          if (!disposed) {
            setState((current) => reconcileAssetWindowState(current, next));
            setError("");
          }
        } while (pending && !disposed);
      } catch (failure) {
        if (!disposed) setError(errorMessage(failure));
      } finally {
        fetching = false;
      }
    };
    refreshRef.current = refresh;
    const unsubscribe = window.beaver.subscribe(() => void refresh());
    const timer = window.setInterval(() => void refresh(), 1500);
    void refresh();
    return () => {
      disposed = true;
      unsubscribe();
      window.clearInterval(timer);
    };
  }, [id]);
  const run = useMemo(
    () => createAssetActionRunner(() => refreshRef.current(), notify),
    [notify],
  );
  return { state, error, run };
}
