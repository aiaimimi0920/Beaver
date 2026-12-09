import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import type { Task } from "../shared/types";
import { call } from "./api";
import {
  LegacyTaskHistory,
  taskHistoryInput,
  taskHistoryIntervalMs,
  type TaskHistoryResponse,
} from "./legacy-task-history";

export function useLegacyTaskHistory(
  task: Pick<Task, "id" | "projectId" | "status" | "updatedAt">,
  showHistory: boolean,
  paneVisible = true,
) {
  const { id, projectId, status, updatedAt } = task;
  const history = useMemo(
    () =>
      new LegacyTaskHistory((cursor) =>
        call<TaskHistoryResponse>(
          "task.events",
          taskHistoryInput(id, projectId, "__TAURI__" in window, cursor),
        ),
      ),
    [id, projectId],
  );
  const [windowVisible, setWindowVisible] = useState(
    () => typeof document === "undefined" || !document.hidden,
  );
  const visible = paneVisible && windowVisible;
  const state = useSyncExternalStore(
    history.subscribe,
    history.getSnapshot,
    history.getSnapshot,
  );

  useEffect(() => {
    const visibilityChanged = () => setWindowVisible(!document.hidden);
    const reconnect = () => {
      if (!document.hidden) void history.reconnect();
    };
    document.addEventListener("visibilitychange", visibilityChanged);
    window.addEventListener("online", reconnect);
    window.addEventListener("focus", reconnect);
    return () => {
      document.removeEventListener("visibilitychange", visibilityChanged);
      window.removeEventListener("online", reconnect);
      window.removeEventListener("focus", reconnect);
      history.close();
    };
  }, [history]);

  const running = status === "running";
  // The pane stays mounted for its draft. Stop accepting old reads when its
  // visibility commits, before they can update a hidden conversation.
  useLayoutEffect(() => {
    void history.observe({
      visible: visible && !document.hidden,
      running,
      showHistory,
      revision: `${status}:${updatedAt}`,
    });
  }, [history, visible, running, status, updatedAt, showHistory]);
  useEffect(() => {
    if (!visible || !running) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) void history.poll();
    }, taskHistoryIntervalMs);
    return () => window.clearInterval(timer);
  }, [history, visible, running]);

  return { ...state, visible, retry: history.retry };
}
