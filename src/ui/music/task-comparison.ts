import { z } from "zod";
import type { Change, Task } from "../../shared/types";
import { scoreGrid } from "./score-grid";

type TaskIdentity = Pick<Task, "id" | "projectId" | "status">;
export type Comparison = {
  id: string;
  projectId: string;
  path: string;
  before: string;
  after: string;
};
export type DrumChange = {
  bar: number;
  steps: { index: number; before: string; after: string }[];
};

const hash = z.string().regex(/^[0-9a-f]{64}$/);
const side = z.strictObject({
  revision: hash,
  text: z.string().min(1).max(32768),
});
const pair = z.strictObject({
  id: z.string(),
  projectId: z.string(),
  path: z.string(),
  before: side,
  after: side,
});
const documentSide = side.extend({ path: z.string() });

export function comparisons(
  task: TaskIdentity,
  changes: Change[],
): Comparison[] {
  if (!["completed", "rolledBack", "conflict"].includes(task.status)) return [];
  return changes.flatMap(({ path, before, after }) =>
    path.endsWith(".bmus") && before && after && before !== after
      ? [{ id: task.id, projectId: task.projectId, path, before, after }]
      : [],
  );
}

async function matches(source: z.infer<typeof side>, revision: string) {
  if (source.revision !== revision) return false;
  const bytes = new TextEncoder().encode(source.text);
  if (
    bytes.length > 32768 ||
    source.text.includes("\0") ||
    new TextDecoder().decode(bytes) !== source.text
  )
    return false;
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return (
    Array.from(digest, (v) => v.toString(16).padStart(2, "0")).join("") ===
    revision
  );
}

export async function readCurrentScore(path: string, raw: unknown) {
  const result = documentSide.safeParse(raw);
  if (
    !result.success ||
    result.data.path !== path ||
    !(await matches(result.data, result.data.revision))
  )
    throw new Error("无法核对项目中当前乐谱的路径或版本。");
  return result.data;
}

// Only the two compiled snapshots can reach this comparison. Blank out
// the literal drum cells at matched bar positions, never stringify JSON:
// even a whitespace edit elsewhere must invalidate the byte-level claim.
export function compareDrums(before: string, after: string) {
  const a = scoreGrid(before);
  const b = scoreGrid(after);
  if (!a || !b || a.bars.length !== b.bars.length) return;
  const bars: DrumChange[] = [];
  let cells = 0;
  let exact = before.length === after.length;
  let cursor = 0;
  for (const [i, row] of a.bars.entries()) {
    const next = b.bars[i]!;
    if (row.pattern === next.pattern) continue;
    const steps = [...row.pattern].flatMap((hit, index) =>
      hit === next.pattern[index]
        ? []
        : [{ index, before: hit, after: next.pattern[index]! }],
    );
    bars.push({ bar: i, steps });
    cells += steps.length;
    exact &&=
      row.offset === next.offset &&
      before.slice(cursor, row.offset) === after.slice(cursor, next.offset);
    cursor = row.offset + 16;
  }
  const onlyDrums =
    cells > 0 && exact && before.slice(cursor) === after.slice(cursor);
  return { bars, cells, onlyDrums };
}

export async function readComparison(intent: Comparison, raw: unknown) {
  const result = pair.safeParse(raw);
  if (!result.success) throw new Error("任务乐谱回执无效");
  const { id, projectId, path, before, after } = result.data;
  if (
    id !== intent.id ||
    projectId !== intent.projectId ||
    path !== intent.path ||
    !(await matches(before, intent.before)) ||
    !(await matches(after, intent.after))
  )
    throw new Error("任务或乐谱版本不符，请重新打开对比");
  return {
    original: before.text,
    edited: after.text,
    drums: compareDrums(before.text, after.text),
  };
}
