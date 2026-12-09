import { memo, useMemo, useState, type ReactNode } from "react";
import type { FileSnapshot } from "../../shared/object-import";
import {
  filterImportFiles,
  importFilePage,
  importFilePageSize,
  indexImportFileGroups,
} from "./import-file-viewport";

type Group = {
  readonly id: string;
  readonly name: string;
  readonly paths: readonly string[];
};

function ImportFileBrowser({
  files,
  label,
  children,
}: {
  files: readonly FileSnapshot[];
  label: string;
  children: (visible: readonly FileSnapshot[]) => ReactNode;
}) {
  const [criteria, setCriteria] = useState({ query: "", page: 0 });
  const matches = useMemo(
    () => filterImportFiles(files, criteria.query),
    [files, criteria.query],
  );
  const visible = importFilePage(matches, criteria.page);
  const changePage = (offset: number) =>
    setCriteria((previous) => ({ ...previous, page: visible.page + offset }));
  return (
    <>
      {files.length > importFilePageSize && (
        <>
          <div className="op-dialog-actions" role="group" aria-label={label}>
            <input
              type="search"
              aria-label={label}
              placeholder="按文件路径查找"
              value={criteria.query}
              onChange={(event) =>
                setCriteria({ page: 0, query: event.currentTarget.value })
              }
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.nativeEvent.isComposing)
                  event.preventDefault();
              }}
            />
            {visible.pages > 1 && (
              <>
                <button
                  type="button"
                  aria-disabled={visible.page === 0}
                  onClick={() => {
                    if (visible.page > 0) changePage(-1);
                  }}
                >
                  上一页
                </button>
                <button
                  type="button"
                  aria-disabled={visible.page >= visible.pages - 1}
                  onClick={() => {
                    if (visible.page < visible.pages - 1) changePage(1);
                  }}
                >
                  下一页
                </button>
              </>
            )}
          </div>
          <p className="op-muted" role="status">
            {matches.length
              ? `显示 ${visible.start + 1}–${visible.end} / ${matches.length} 项`
              : "没有匹配的文件"}
            {matches.length !== files.length && `（共 ${files.length} 项）`}
          </p>
        </>
      )}
      {children(visible.files)}
    </>
  );
}

export const ImportFileGrouping = memo(function ImportFileGrouping({
  files,
  groups,
  assign,
}: {
  files: readonly FileSnapshot[];
  groups: readonly Group[];
  assign: (path: string, groupId: string) => void;
}) {
  const membership = useMemo(() => indexImportFileGroups(groups), [groups]);
  return (
    <fieldset className="op-import-folders">
      <legend>文件快照（{files.length} 项）</legend>
      <ImportFileBrowser files={files} label="筛选待分组文件路径">
        {(visible) =>
          visible.map((file) => (
            <label key={file.path} title={file.path}>
              <span>
                {file.relativePath} · {file.kind} · {file.bytes} B
              </span>
              <select
                aria-label={`文件分组 ${file.relativePath}`}
                value={membership.get(file.path)?.id ?? ""}
                onChange={(event) =>
                  assign(file.path, event.currentTarget.value)
                }
              >
                <option value="">未分组</option>
                {groups.map((group) => (
                  <option key={group.id} value={group.id}>
                    {group.name}
                  </option>
                ))}
              </select>
            </label>
          ))
        }
      </ImportFileBrowser>
    </fieldset>
  );
});

export const FrozenImportFiles = memo(function FrozenImportFiles({
  files,
  groups,
  identities,
}: {
  files: readonly FileSnapshot[];
  groups: readonly Group[];
  identities: Readonly<Record<string, string>>;
}) {
  const membership = useMemo(() => indexImportFileGroups(groups), [groups]);
  return (
    <ImportFileBrowser files={files} label="筛选冻结文件路径">
      {(visible) => (
        <ul aria-label="冻结文件">
          {visible.map((file) => (
            <li key={file.path}>
              {file.path} · {file.kind} · {file.bytes} B ·{" "}
              <code>{file.sha256}</code>
              <p>分组：{membership.get(file.path)?.name ?? "未分组"}</p>
              <p>
                目标身份：<code>{identities[file.path]}</code>
              </p>
            </li>
          ))}
        </ul>
      )}
    </ImportFileBrowser>
  );
});
