import { useLayoutEffect, useRef } from "react";
import { z } from "zod";

const storedDraft = z.object({
  text: z.string(),
  delegateText: z.string().default(""),
  answers: z.record(z.string(), z.string()),
  pendingId: z.string().optional(),
  automatic: z.array(z.string()).optional(),
});

export function readTaskConversationDraft(raw: string | null) {
  try {
    return storedDraft.parse(JSON.parse(raw ?? "{}"));
  } catch {
    return {
      text: "",
      delegateText: "",
      answers: {},
      pendingId: undefined,
      automatic: [],
    };
  }
}

export function matchesDelegationReceipt(
  value: unknown,
  source: { id: string; projectId: string },
): value is { id: string } {
  if (!value || typeof value !== "object") return false;
  const result = value as {
    id?: unknown;
    projectId?: unknown;
    parentTaskId?: unknown;
    relation?: unknown;
  };
  return (
    typeof result.id === "string" &&
    result.id.length > 0 &&
    result.id !== source.id &&
    result.projectId === source.projectId &&
    result.parentTaskId === source.id &&
    result.relation === "child"
  );
}

export function loadTaskConversationDraft(key: string) {
  try {
    return readTaskConversationDraft(localStorage.getItem(key));
  } catch {
    return readTaskConversationDraft(null);
  }
}

export function useTaskConversationRoute(
  { id, projectId }: { id: string; projectId: string },
  tab: string,
  visible: boolean,
) {
  const route = useRef<object | null>(null);
  useLayoutEffect(() => {
    route.current = {};
    return () => {
      route.current = null;
    };
  }, [id, projectId, tab, visible]);
  return route;
}
