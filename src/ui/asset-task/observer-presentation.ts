import type { ObserverStatus } from "../../shared/asset-task";

export interface ObserverPresentation {
  connected: boolean;
  taskId: string;
  projectId: string | undefined;
  sessionId: string | undefined;
  generation: string | undefined;
  busyOperation: string | undefined;
  error: string | undefined;
}

// Protocol heartbeats, camera acknowledgements and raw frames are still
// consumed by the observer, but do not by themselves change the status UI.
export function presentObserverStatus(
  previous: ObserverPresentation | null,
  status: ObserverStatus,
): ObserverPresentation {
  const busyOperation = status.busy?.operation;
  const error = status.error ?? undefined;
  if (
    previous?.connected === status.connected &&
    previous.taskId === status.taskId &&
    previous.projectId === status.projectId &&
    previous.sessionId === status.sessionId &&
    previous.generation === status.generation &&
    previous.busyOperation === busyOperation &&
    previous.error === error
  )
    return previous;
  return {
    connected: status.connected,
    taskId: status.taskId,
    projectId: status.projectId,
    sessionId: status.sessionId,
    generation: status.generation,
    busyOperation,
    error,
  };
}

export function disconnectedObserverStatus(
  previous: ObserverPresentation | null,
): ObserverPresentation | null {
  return previous?.connected ? { ...previous, connected: false } : previous;
}
