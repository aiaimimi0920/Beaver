import { z } from "zod";
import type { Project } from "./types";
import {
  blueprintSchema,
  defaultBlueprint,
  type ProjectBlueprint,
} from "./project-blueprint";

export const overviewFields = {
  name: "游戏名称",
  genres: "主副类别",
  theme: "游戏主题",
  audience: "目标评级",
  size: "游戏规模",
  style: "表现风格",
  online: "在线多人设定",
} as const;

export const overviewSchema = z
  .object({
    name: z
      .string()
      .trim()
      .min(1, "请填写游戏名称")
      .max(80, "游戏名称不能超过 80 个字符")
      .regex(/^[^\x00-\x1f]+$/, "游戏名称不能包含控制字符"),
    genres: blueprintSchema.shape.genres,
    theme: blueprintSchema.shape.theme,
    audience: blueprintSchema.shape.audience,
    size: blueprintSchema.shape.size,
    style: blueprintSchema.shape.style,
    online: blueprintSchema.shape.online,
  })
  .strict();
export type ProjectOverview = z.infer<typeof overviewSchema>;
export interface OverviewDraft {
  value: ProjectOverview;
  revision: number;
}

export function overviewFromPlan(
  name: string,
  plan: ProjectBlueprint,
): ProjectOverview {
  return {
    name,
    genres: plan.genres,
    theme: plan.theme,
    audience: plan.audience,
    size: plan.size,
    style: plan.style,
    online: plan.online,
  };
}
export function projectOverview(project: Project): ProjectOverview {
  return overviewFromPlan(
    project.name,
    project.blueprint ?? defaultBlueprint(project.design),
  );
}
export function changedOverviewFields(
  before: ProjectOverview,
  after: ProjectOverview,
): string[] {
  return (Object.keys(overviewFields) as (keyof ProjectOverview)[])
    .filter((key) => JSON.stringify(before[key]) !== JSON.stringify(after[key]))
    .map((key) => overviewFields[key]);
}
export function overviewBlueprint(
  value: ProjectOverview,
  base: ProjectBlueprint,
): ProjectBlueprint {
  const { name: _name, ...settings } = value;
  return { ...base, ...settings };
}

type OverviewChoiceField = Exclude<keyof ProjectOverview, "name">;

function sameOverviewChoice(
  field: OverviewChoiceField,
  left: ProjectOverview,
  right: ProjectOverview,
) {
  switch (field) {
    case "genres":
      return (
        left.genres.length === right.genres.length &&
        left.genres.every((genre, i) => genre === right.genres[i])
      );
    case "theme":
      return (
        left.theme.mode === right.theme.mode &&
        left.theme.value === right.theme.value
      );
    case "online": {
      const a = left.online;
      const b = right.online;
      return (
        a.enabled === b.enabled &&
        a.topology === b.topology &&
        Object.is(a.playersPerSession, b.playersPerSession) &&
        Object.is(a.peakCcu, b.peakCcu) &&
        Object.is(a.serverCount, b.serverCount) &&
        a.region === b.region
      );
    }
    default:
      return left[field] === right[field];
  }
}

export function resolveOverviewChoiceDraft(
  original: ProjectOverview,
  local: ProjectOverview,
  current: ProjectOverview,
  field: OverviewChoiceField,
):
  | { kind: "unchanged" | "apply"; value: ProjectOverview }
  | { kind: "conflict" } {
  if (
    sameOverviewChoice(field, original, local) ||
    sameOverviewChoice(field, local, current)
  )
    return { kind: "unchanged", value: current };
  if (!sameOverviewChoice(field, original, current))
    return { kind: "conflict" };
  return { kind: "apply", value: { ...current, [field]: local[field] } };
}
