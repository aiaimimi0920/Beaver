import { useMemo, useState, useSyncExternalStore } from "react";
import type { ObjectTaskDefinitionRevision } from "../../shared/object-task-revisions";
import { Field } from "../components";
import { ObjectTaskDefinitionComparison } from "./ObjectTaskDefinitionComparison";
import type { ObjectTaskRevisionHistoryStore } from "./object-task-revision-history";
import {
  compactRevisionHistory,
  filterRevisionHistory,
  revisionHistoryLabel,
} from "./object-task-revision-history-view";

interface HistoryView {
  search: string;
  open: ReadonlySet<string>;
}

const emptyView: HistoryView = { search: "", open: new Set() };

export function ObjectTaskRevisionHistory({
  store,
}: {
  store: ObjectTaskRevisionHistoryStore;
}) {
  const state = useSyncExternalStore(
    store.subscribe,
    store.getSnapshot,
    store.getSnapshot,
  );
  const [view, setView] = useState({ store, ...emptyView });
  const activeView = view.store === store ? view : emptyView;
  const updateView = (update: (current: HistoryView) => HistoryView) =>
    setView((old) => {
      const current = old.store === store ? old : emptyView;
      const next = update(current);
      return next === current ? old : { store, ...next };
    });
  const compact = useMemo(
    () => compactRevisionHistory(state.entries),
    [state.entries],
  );
  const search = compact ? activeView.search : "";
  const visible = useMemo(
    () => filterRevisionHistory(state.entries, search),
    [state.entries, search],
  );
  return (
    <section
      className="object-task-revision-history"
      aria-label="任务定义修订历史"
      aria-busy={state.loading}
    >
      <header>
        <h3>修订历史</h3>
        <button
          disabled={state.loading}
          onClick={() => {
            void store.load();
          }}
        >
          重新读取修订历史
        </button>
      </header>
      {state.loading && <p role="status">正在读取修订历史…</p>}
      {state.error && <p role="alert">修订历史读取失败：{state.error}</p>}
      {state.loaded && !state.entries.length && <p>该任务尚无定义修订记录。</p>}
      {compact && (
        <>
          <Field label="搜索修订历史">
            <input
              type="search"
              value={search}
              placeholder="版本、原因、前后定义或任务 ID"
              onChange={(event) => {
                const value = event.currentTarget.value;
                updateView((current) => ({ ...current, search: value }));
              }}
            />
          </Field>
          <p role="status">
            {search.trim()
              ? `找到 ${visible.length} / ${state.entries.length} 项修订`
              : `共 ${state.entries.length} 项修订，展开可查看完整记录。`}
          </p>
        </>
      )}
      <ol>
        {visible.map((entry) => {
          const key = JSON.stringify([
            entry.projectId,
            entry.taskId,
            entry.requestId,
          ]);
          const open = activeView.open.has(key);
          return (
            <li key={key}>
              <details
                open={open}
                onToggle={(event) => {
                  const expanded = event.currentTarget.open;
                  updateView((current) => {
                    if (current.open.has(key) === expanded) return current;
                    const openKeys = new Set(current.open);
                    if (expanded) openKeys.add(key);
                    else openKeys.delete(key);
                    return { ...current, open: openKeys };
                  });
                }}
              >
                <summary tabIndex={0}>{revisionHistoryLabel(entry)}</summary>
                {(!compact || open) && <RevisionHistoryBody entry={entry} />}
              </details>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function RevisionHistoryBody({
  entry,
}: {
  entry: ObjectTaskDefinitionRevision;
}) {
  return (
    <>
      <p>
        采纳者：项目所有者（{entry.adoptedBy}） ·{" "}
        <time dateTime={entry.createdAt}>{entry.createdAt}</time>
      </p>
      <p className="object-task-revision-reason">修订原因：{entry.reason}</p>
      <p>
        请求 ID：<code>{entry.requestId}</code>
      </p>
      <ObjectTaskDefinitionComparison
        before={entry.before}
        after={entry.after}
      />
      <p>当时的影响任务：</p>
      <ul aria-label="历史修订影响的任务">
        {entry.affectedTaskIds.map((id) => (
          <li key={id}>
            <code>{id}</code>
          </li>
        ))}
      </ul>
    </>
  );
}
