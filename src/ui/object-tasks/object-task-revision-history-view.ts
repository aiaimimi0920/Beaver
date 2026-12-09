import type {
  ObjectTaskDefinition,
  ObjectTaskDefinitionRevision,
} from "../../shared/object-task-revisions";
import { objectTaskRequirementLabels } from "./ObjectTaskRequirementField";

export function revisionHistoryLabel(entry: ObjectTaskDefinitionRevision) {
  return `任务版本 ${entry.previousTaskRevision} → ${entry.taskRevision} · 计划版本 ${entry.previousPlanRevision} → ${entry.planRevision}`;
}

// Approximate the existing comparison markup, not the size of the receipt.
// Once a closed history would mount ~1,200 elements, keep just its summaries.
export function compactRevisionHistory(
  entries: readonly ObjectTaskDefinitionRevision[],
): boolean {
  let cost = 0;
  for (const entry of entries) {
    cost +=
      40 +
      2 *
        (entry.before.dependsOn.length +
          entry.after.dependsOn.length +
          entry.affectedTaskIds.length);
    if (cost >= 1200) return true;
  }
  return false;
}

function definitionMatches(
  definition: ObjectTaskDefinition,
  includes: (value: string) => boolean,
): boolean {
  return (
    includes(definition.title) ||
    includes(definition.prompt) ||
    includes(definition.acceptance) ||
    includes(definition.pendingPlanning) ||
    includes(definition.requirement) ||
    includes(objectTaskRequirementLabels[definition.requirement]) ||
    definition.dependsOn.some(includes)
  );
}

export function filterRevisionHistory(
  entries: readonly ObjectTaskDefinitionRevision[],
  search: string,
): readonly ObjectTaskDefinitionRevision[] {
  const query = search.trim().toLowerCase();
  if (!query) return entries;
  const includes = (value: string) => value.toLowerCase().includes(query);
  return entries.filter(
    (entry) =>
      includes(revisionHistoryLabel(entry)) ||
      includes(entry.reason) ||
      includes(entry.requestId) ||
      includes(entry.createdAt) ||
      includes(`项目所有者（${entry.adoptedBy}）`) ||
      definitionMatches(entry.before, includes) ||
      definitionMatches(entry.after, includes) ||
      entry.affectedTaskIds.some(includes),
  );
}
