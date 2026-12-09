import { useMemo, useRef, useState } from "react";
import type {
  ObjectTaskPlan,
  ObjectTaskSnapshot,
} from "../../shared/object-tasks";

export type DependencyPicker = {
  projectId: string;
  taskId: string;
  draft: { plan: ObjectTaskPlan; snapshot: ObjectTaskSnapshot };
};

export function dependencyPickerOptions(
  context: DependencyPicker,
  ids: readonly string[],
) {
  const saved = context.draft.snapshot.tasks.filter(
    (task) => task.projectId === context.projectId,
  );
  const blocked = new Set([
    context.taskId,
    ...ids,
    ...saved
      .filter((task) => task.status === "cancelled")
      .map((task) => task.id),
  ]);
  const items = new Map<
    string,
    { id: string; title: string; saved: boolean }
  >();
  for (const task of context.draft.plan.tasks) {
    if (!blocked.has(task.id) && !items.has(task.id))
      items.set(task.id, { id: task.id, title: task.title, saved: false });
  }
  for (const task of saved) {
    if (!blocked.has(task.id) && !items.has(task.id))
      items.set(task.id, { id: task.id, title: task.title, saved: true });
  }
  return [...items.values()];
}

export function parseObjectTaskDependencyInput(text: string): string[] {
  return text
    .split(/[,，]/u)
    .map((id) => id.trim())
    .filter(Boolean);
}

export function ObjectTaskDependencyInput({
  ids,
  onChange,
  picker,
}: {
  ids: readonly string[];
  onChange: (ids: string[]) => void;
  picker?: DependencyPicker;
}) {
  const canonical = ids.join(", ");
  const [edit, setEdit] = useState<{ text: string; echo: string } | null>(null);
  const [expanded, setExpanded] = useState(false);
  const currentEdit = edit?.echo === canonical ? edit : null;
  // Keep spacing/separators while typing; drop it when authoritative IDs change.
  if (edit && !currentEdit) setEdit(null);
  return (
    <>
      <label>
        依赖任务 ID（逗号分隔）
        <input
          value={currentEdit?.text ?? canonical}
          spellCheck={false}
          onChange={(event) => {
            const text = event.currentTarget.value;
            const next = parseObjectTaskDependencyInput(text);
            const echo = next.join(", ");
            setEdit({ text, echo });
            if (echo !== canonical) onChange(next);
          }}
          onBlur={() => setEdit(null)}
        />
      </label>
      {picker && (
        <details onToggle={(event) => setExpanded(event.currentTarget.open)}>
          <summary>从当前项目选择依赖</summary>
          {expanded && (
            <KnownDependencyPicker
              picker={picker}
              ids={ids}
              onChange={onChange}
            />
          )}
        </details>
      )}
    </>
  );
}

function KnownDependencyPicker({
  picker,
  ids,
  onChange,
}: {
  picker: DependencyPicker;
  ids: readonly string[];
  onChange: (ids: string[]) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [selection, setSelection] = useState("");
  const available = useMemo(
    () => dependencyPickerOptions(picker, ids),
    [picker, ids],
  );
  const needle = query.trim().toLowerCase();
  const matching = needle
    ? available.filter(
        ({ id, title }) =>
          id.toLowerCase().includes(needle) ||
          title.toLowerCase().includes(needle),
      )
    : available;
  const visible = matching.slice(0, 48);
  const chosen = visible.find((value) => value.id === selection);
  if (selection && !chosen) setSelection("");
  const capped = ids.length >= 500;
  return (
    <div>
      <label>
        搜索依赖任务
        <input
          type="search"
          ref={input}
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setSelection("");
          }}
        />
      </label>
      <label>
        已知任务
        <select
          value={chosen?.id ?? ""}
          onChange={(event) => setSelection(event.target.value)}
        >
          <option value="">选择任务</option>
          {visible.map(({ id, title, saved }) => (
            <option key={id} value={id}>
              {title ? title + " · " : ""}
              {id}
              {saved ? "（已提交）" : ""}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        disabled={!chosen || capped}
        onClick={() => {
          if (!chosen || capped) return;
          onChange([...ids, chosen.id]);
          setSelection("");
          input.current?.focus();
        }}
      >
        添加此依赖
      </button>
      <small role="status">
        {capped
          ? "已达到 500 个依赖"
          : matching.length === 0
            ? "没有匹配且可添加的任务。"
            : matching.length > visible.length
              ? `显示 ${visible.length} / ${matching.length} 项，请用标题或 ID 缩小范围。`
              : `${matching.length} 个可添加任务。`}
        仍可手动填写 ID。保存时核对实际依赖关系。
      </small>
    </div>
  );
}
