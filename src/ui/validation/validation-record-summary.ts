import type { Task } from "../../shared/types";
import {
  running,
  tone,
  type ValidationData,
  type ValidationRun,
} from "./types";

export function validationRunCounts(runs: readonly ValidationRun[]) {
  let active = 0;
  let passed = 0;
  let attention = 0;
  const counted = new Set<string | undefined>();
  for (const run of runs) {
    if (running(run)) active++;
    // The returned history is newest-first. Keep the original group key and
    // first record, including same-time, historical and no-definition entries.
    const key = run.kind === "code" ? "code" : run.flow?.id;
    if (counted.has(key)) continue;
    counted.add(key);
    const state = tone(run);
    if (state === "good") passed++;
    if (state === "bad" || state === "attention") attention++;
  }
  return { active, passed, attention };
}

export function coverageTaskTitles(
  coverage: readonly ValidationData["coverage"][number][],
  tasks: readonly Pick<Task, "id" | "title">[],
) {
  const unmatched = new Set(coverage.map((item) => item.taskId));
  const titles = new Map<string, string>();
  if (unmatched.size === 0) return titles;
  for (const task of tasks) {
    const id = task.id;
    if (!unmatched.delete(id)) continue;
    // Match Array.find: do not allow a later duplicate to replace the first.
    titles.set(id, task.title);
    if (unmatched.size === 0) break;
  }
  return titles;
}
