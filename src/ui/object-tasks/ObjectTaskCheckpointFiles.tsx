import {
  Fragment,
  useId,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import type { ObjectExecution } from "../../shared/object-attempts";
import type { ObjectAttemptFile } from "./object-attempt-file";
import { ObjectAttemptFilePreview } from "./ObjectAttemptFilePreview";

const pageSize = 100;
type Checkpoints = ObjectExecution["checkpoints"];

type FileBrowse = {
  viewer: ObjectAttemptFile;
  page: number;
  query: string;
  changesOnly: boolean;
};

function checkpointSha(snapshot: Checkpoints["output"], path: string) {
  return snapshot && Object.hasOwn(snapshot, path)
    ? (snapshot[path] ?? null)
    : null;
}

const comparablePath = (text: string) =>
  text.toLowerCase().replaceAll("\\", "/");

export function matchingCheckpointPaths(
  checkpoints: Checkpoints,
  paths: readonly string[],
  query: string,
  changesOnly: boolean,
) {
  const { input, output } = checkpoints;
  const needle = comparablePath(query.trim());
  const onlyChanged = changesOnly && output !== null;
  if (!needle && !onlyChanged) return paths;
  return paths.filter(
    (path) =>
      (!needle || comparablePath(path).includes(needle)) &&
      (!onlyChanged ||
        checkpointSha(input, path) !== checkpointSha(output, path)),
  );
}

type CheckpointFilesProps = {
  checkpoints: Checkpoints;
  outputCaptured: boolean;
  viewer: ObjectAttemptFile;
};

export function ObjectTaskCheckpointFiles(props: CheckpointFilesProps) {
  const getRequest = () => props.viewer.getSnapshot().request;
  const request = useSyncExternalStore(
    props.viewer.subscribe,
    getRequest,
    getRequest,
  );
  // Preserve a preview already selected by the caller. All other tables stay
  // out of the tree until visited, then keep their search and preview state.
  const [disclosure, setDisclosure] = useState({ open: false, visited: false });
  return (
    <details
      onToggle={(event) => {
        if (event.target !== event.currentTarget) return;
        const open = event.currentTarget.open;
        setDisclosure((previous) =>
          previous.open === open
            ? previous
            : { open, visited: previous.visited || open },
        );
      }}
    >
      <summary>查看冻结输入/输出文件清单</summary>
      {(disclosure.visited || request) && (
        <ObjectTaskCheckpointFileDetails
          {...props}
          detailsOpen={disclosure.open}
          request={request}
        />
      )}
    </details>
  );
}

export function ObjectTaskCheckpointFileDetails({
  checkpoints,
  outputCaptured,
  viewer,
  detailsOpen,
  request,
}: CheckpointFilesProps & {
  detailsOpen: boolean;
  request: ReturnType<ObjectAttemptFile["getSnapshot"]>["request"];
}) {
  const [browseState, setBrowse] = useState<FileBrowse>();
  const browse =
    browseState?.viewer === viewer
      ? browseState
      : {
          viewer,
          page: 0,
          query: "",
          changesOnly: false,
        };
  const search = useRef<HTMLInputElement>(null);
  const pane = useId();
  const opener = useRef<HTMLButtonElement>(null);
  const close = () => {
    viewer.cancel();
    if (pinnedPath) search.current?.focus();
    else opener.current?.focus();
    opener.current = null;
  };
  const select = (
    button: HTMLButtonElement,
    checkpoint: "input" | "output",
    path: string,
    hash: string,
  ) => {
    opener.current = button;
    if (
      request?.checkpoint === checkpoint &&
      request.path === path &&
      request.sha256 === hash
    )
      close();
    else void viewer.open(checkpoint, path, hash);
  };
  const changePage = (next: number) => {
    opener.current = null;
    if (request) viewer.cancel();
    setBrowse({ ...browse, page: next });
  };
  const { input, output } = checkpoints;
  const changesOnly = browse.changesOnly && output !== null;
  const paths = useMemo(
    () =>
      [
        ...new Set([...Object.keys(input), ...Object.keys(output ?? {})]),
      ].sort(),
    [input, output],
  );
  const matches = useMemo(
    () =>
      matchingCheckpointPaths(
        { input, output },
        paths,
        browse.query,
        changesOnly,
      ),
    [input, output, paths, browse.query, changesOnly],
  );
  const pages = Math.max(1, Math.ceil(matches.length / pageSize));
  const currentPage = Math.min(browse.page, pages - 1);
  const pagePaths = matches.slice(
    currentPage * pageSize,
    (currentPage + 1) * pageSize,
  );
  // Keep an already opened, still-valid preview mounted when a search would
  // otherwise remove its row. It is not counted as an extra search match.
  const pinnedPath =
    request &&
    !pagePaths.includes(request.path) &&
    checkpointSha(
      request.checkpoint === "input" ? input : output,
      request.path,
    ) === request.sha256
      ? request.path
      : undefined;
  const visiblePaths = pinnedPath
    ? [...pagePaths, pinnedPath].sort()
    : pagePaths;
  return (
    <>
      <p>
        输入 {Object.keys(input).length} 个文件；
        {output === null
          ? "输出清单尚不可用"
          : `输出 ${Object.keys(output).length} 个文件`}
        。 清单来自本次检查点，SHA-256
        表示文件内容摘要；不读取当前工作区，不表示已验收或发布。
      </p>
      {output === null && (
        <p role="status">
          {outputCaptured
            ? "输出已保存，请点击刷新文件清单读取。"
            : "输出尚未冻结，暂不计算新增、修改或删除。"}
        </p>
      )}
      {paths.length > 0 && (
        <div aria-label="冻结文件筛选">
          <label>
            查找冻结文件路径
            <input
              type="search"
              ref={search}
              value={browse.query}
              onChange={(event) =>
                setBrowse({
                  ...browse,
                  page: 0,
                  query: event.currentTarget.value,
                })
              }
            />
          </label>{" "}
          <label>
            <input
              type="checkbox"
              disabled={output === null}
              checked={changesOnly}
              onChange={(event) =>
                setBrowse({
                  ...browse,
                  page: 0,
                  changesOnly: event.currentTarget.checked,
                })
              }
            />
            只看新增、修改和删除
          </label>
          {(browse.query.trim() || changesOnly || pinnedPath) && (
            <p role="status">
              {matches.length
                ? `匹配 ${matches.length} / ${paths.length} 项`
                : "没有匹配的冻结文件"}
              {pinnedPath && "；当前预览仍保留。"}
            </p>
          )}
        </div>
      )}
      {visiblePaths.length === 0 ? (
        <p>
          {paths.length
            ? "请调整路径或变更筛选条件。"
            : output === null
              ? "输入检查点为空。"
              : "输入和输出检查点均为空。"}
        </p>
      ) : (
        <table
          aria-label="本次尝试冻结文件对照"
          style={{ overflowWrap: "anywhere" }}
        >
          <thead>
            <tr>
              <th>文件</th>
              <th>变化</th>
              <th>输入 SHA-256</th>
              <th>输出 SHA-256</th>
            </tr>
          </thead>
          <tbody>
            {visiblePaths.map((path) => {
              const before = checkpointSha(input, path);
              const after = checkpointSha(output, path);
              const inputOpen =
                request?.path === path &&
                request.checkpoint === "input" &&
                request.sha256 === before;
              const outputOpen =
                request?.path === path &&
                request.checkpoint === "output" &&
                request.sha256 === after;
              const change =
                output === null
                  ? "待冻结"
                  : before === null
                    ? "新增"
                    : after === null
                      ? "删除"
                      : before === after
                        ? "未变"
                        : "修改";
              return (
                <Fragment key={path}>
                  <tr>
                    <td>
                      {path}
                      {path === pinnedPath && <small> · 当前预览</small>}
                    </td>
                    <td>{change}</td>
                    <td>
                      {before ?? "不存在"}
                      {before && (
                        <button
                          type="button"
                          aria-expanded={inputOpen}
                          aria-controls={inputOpen ? pane : undefined}
                          onClick={(event) =>
                            select(event.currentTarget, "input", path, before)
                          }
                        >
                          查看输入
                        </button>
                      )}
                    </td>
                    <td>
                      {output === null ? "尚不可用" : (after ?? "不存在")}
                      {after && (
                        <button
                          type="button"
                          aria-expanded={outputOpen}
                          aria-controls={outputOpen ? pane : undefined}
                          onClick={(event) =>
                            select(event.currentTarget, "output", path, after)
                          }
                        >
                          查看输出
                        </button>
                      )}
                    </td>
                  </tr>
                  {(inputOpen || outputOpen) && (
                    <tr>
                      <td id={pane} colSpan={4}>
                        <ObjectAttemptFilePreview
                          session={viewer}
                          onClose={close}
                          visible={detailsOpen}
                        />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      )}
      {pages > 1 && (
        <nav aria-label="冻结文件分页">
          <button
            disabled={currentPage === 0}
            onClick={() => changePage(currentPage - 1)}
          >
            上一页
          </button>
          <span>
            第 {currentPage + 1} / {pages} 页，共 {matches.length} 项
          </span>
          <button
            disabled={currentPage + 1 === pages}
            onClick={() => changePage(currentPage + 1)}
          >
            下一页
          </button>
        </nav>
      )}
    </>
  );
}
