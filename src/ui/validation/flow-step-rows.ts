import type { Step } from "./flow";

interface FlowStepRowIds {
  readonly ids: readonly number[];
  readonly nextId: number;
}

type FlowStepListEdit =
  { kind: "append"; step: Step } | { kind: "remove" | "moveUp"; index: number };

export function initialFlowStepRowIds(steps: readonly Step[]): FlowStepRowIds {
  return { ids: steps.map((_step, index) => index), nextId: steps.length };
}

export function flowStepRowIndex(
  steps: readonly Step[],
  rows: FlowStepRowIds,
  rowId: number,
) {
  if (steps.length !== rows.ids.length) return -1;
  return rows.ids.indexOf(rowId);
}

// Row IDs belong to the editor, not to editable/possibly duplicate step IDs.
// Keep identity and data moving together without sending an editor ID to Core.
export function editFlowStepRows(
  steps: readonly Step[],
  rows: FlowStepRowIds,
  edit: FlowStepListEdit,
) {
  if (steps.length !== rows.ids.length) return;
  if (edit.kind === "append")
    return {
      steps: [...steps, edit.step],
      rows: { ids: [...rows.ids, rows.nextId], nextId: rows.nextId + 1 },
    };
  const { index } = edit;
  if (!steps[index]) return;
  if (edit.kind === "remove")
    return {
      steps: steps.filter((_, position) => position !== index),
      rows: {
        ...rows,
        ids: rows.ids.filter((_, position) => position !== index),
      },
    };
  if (index < 1) return;
  const nextSteps = [...steps];
  const ids = [...rows.ids];
  [nextSteps[index - 1], nextSteps[index]] = [
    nextSteps[index]!,
    nextSteps[index - 1]!,
  ];
  [ids[index - 1], ids[index]] = [ids[index]!, ids[index - 1]!];
  return { steps: nextSteps, rows: { ...rows, ids } };
}
