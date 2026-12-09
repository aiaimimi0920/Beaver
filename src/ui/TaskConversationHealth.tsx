import { useEffect, useMemo, useState } from "react";
import type { TaskEvent } from "../shared/types";
import { executionStatus } from "../shared/task-conversation";
import { taskHistoryIntervalMs } from "./legacy-task-history";

export function TaskConversationHealth({
  events,
  updatedAt,
  visible,
}: {
  events: TaskEvent[];
  updatedAt: string;
  visible: boolean;
}) {
  const since = Date.parse(updatedAt);
  const latest = useMemo(
    () =>
      events.findLast(
        (event) =>
          event.kind === "execution" && Date.parse(event.time) >= since,
      ),
    [events, since],
  );
  const [clock, setClock] = useState(Date.now);
  const hasLatest = Boolean(latest);
  useEffect(() => {
    if (!visible || !hasLatest) return;
    const tick = () => {
      if (!document.hidden) setClock(Date.now());
    };
    tick();
    const timer = window.setInterval(tick, taskHistoryIntervalMs);
    return () => window.clearInterval(timer);
  }, [visible, hasLatest]);
  return (
    (latest && executionStatus([latest], clock, since)) ||
    "正在准备执行 · 等待期间不会自动重放操作"
  );
}
