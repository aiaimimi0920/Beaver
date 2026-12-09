import { useEffect, useState } from "react";
import type { ObjectAttemptCheckRequest } from "../../shared/object-attempt-checks";
import {
  objectAttemptTargetSchema,
  type ObjectExecution,
} from "../../shared/object-attempts";
import { ObjectAttemptCheckPanel } from "./ObjectAttemptCheckPanel";
import type { ObjectTaskExecution } from "./object-task-execution";

type Attempt = ObjectExecution["attempt"];
const targetFields = Object.keys(objectAttemptTargetSchema.shape) as Array<
  keyof Attempt["target"]
>;

export function matchesAttemptCheck(
  attempt: Attempt,
  request: ObjectAttemptCheckRequest,
): boolean {
  return (
    attempt.outputCaptured &&
    attempt.projectId === request.projectId &&
    targetFields.every(
      (field) => attempt.target[field] === request.target[field],
    )
  );
}

type CheckHistoryProps = {
  execution: ObjectTaskExecution;
  attempt: Attempt;
  selectedRequestId?: string;
};

export function ObjectAttemptCheckHistory(props: CheckHistoryProps) {
  // Awaiting-gate reports also drive stage advance and candidate review.
  if (props.attempt.state === "awaitingGate")
    return (
      <ObjectAttemptCheckPanel
        session={props.execution.checksFor(props.attempt)}
        selectedRequestId={props.selectedRequestId}
      />
    );
  return <HistoricalAttemptChecks {...props} />;
}

function HistoricalAttemptChecks({
  execution,
  attempt,
  selectedRequestId,
}: CheckHistoryProps) {
  const linked = selectedRequestId !== undefined;
  const [disclosure, setDisclosure] = useState(() => ({
    open: linked,
    visited: linked,
  }));
  useEffect(() => {
    if (selectedRequestId !== undefined)
      setDisclosure((old) => (old.open ? old : { open: true, visited: true }));
  }, [selectedRequestId]);
  const read = disclosure.visited || linked;
  return (
    <details
      open={disclosure.open}
      onToggle={(event) => {
        if (event.target !== event.currentTarget) return;
        const open = event.currentTarget.open;
        setDisclosure((old) =>
          old.open === open ? old : { open, visited: old.visited || open },
        );
      }}
    >
      <summary>{read ? "历史技术检查" : "历史技术检查（展开读取）"}</summary>
      {read && (
        <ObjectAttemptCheckPanel
          session={execution.checksFor(attempt)}
          selectedRequestId={selectedRequestId}
        />
      )}
    </details>
  );
}
