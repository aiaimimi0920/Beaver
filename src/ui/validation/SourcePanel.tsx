import { useEffect, useState } from "react";
import { call } from "../api";
import { Field } from "../components";
import { errorMessage } from "../notification-state";
import type { SourceReference } from "./flow";
import type { ValidationRun } from "./types";

interface Source {
  path: string;
  snapshotId: string;
  sha256: string;
  historical: string;
  current: string | null;
}

type HistoricalSource = Omit<Source, "current">;
type Observation =
  | { request: number; scope: string; source: Source; problem?: never }
  | { request: number; scope: string; problem: string; source?: never };

const relative = (path: string) => path.replace(/^res:\/\//, "");

export function exactSourceReceipt(
  path: string,
  snapshotId: string,
  value: unknown,
): Source {
  if (!value || typeof value !== "object")
    throw new Error("来源代码回执无效。");
  const source = value as Partial<Source>;
  if (source.path !== relative(path) || source.snapshotId !== snapshotId)
    throw new Error("来源代码回执与所选文件或历史快照不一致。");
  if (
    typeof source.historical !== "string" ||
    !(source.current === null || typeof source.current === "string") ||
    typeof source.sha256 !== "string" ||
    !/^[a-f0-9]{64}$/.test(source.sha256)
  )
    throw new Error("来源代码回执无效。");
  return source as Source;
}

export function visibleSourceComparison(
  request: number,
  scope: string,
  observation?: Observation,
  remembered?: { scope: string; source: HistoricalSource },
) {
  const active =
    observation?.request === request && observation.scope === scope
      ? observation
      : undefined;
  return {
    pending: !active,
    problem: active?.problem,
    current: active?.source,
    historical:
      active?.source ??
      (remembered?.scope === scope ? remembered.source : undefined),
  };
}

export function SourcePanel({
  run,
  references,
}: {
  run: ValidationRun;
  references: SourceReference[];
}) {
  return (
    <ScopedSourcePanel
      key={JSON.stringify([run.projectId, run.id, run.snapshotId])}
      run={run}
      references={references}
    />
  );
}

function ScopedSourcePanel({
  run,
  references,
}: {
  run: ValidationRun;
  references: SourceReference[];
}) {
  const [{ path, request }, select] = useState({ path: "", request: 0 });
  const [observation, observe] = useState<Observation>();
  const [remembered, remember] = useState<{
    scope: string;
    source: HistoricalSource;
  }>();
  const { projectId, id: runId, snapshotId } = run;
  const scope = JSON.stringify([projectId, runId, snapshotId, relative(path)]);
  const { pending, problem, current, historical } = visibleSourceComparison(
    request,
    scope,
    observation,
    remembered,
  );
  const setPath = (next: string) =>
    select((old) =>
      next === old.path ? old : { path: next, request: old.request + 1 },
    );
  const refresh = () => select((old) => ({ ...old, request: old.request + 1 }));

  useEffect(() => {
    if (!path) return;
    let active = true;
    // One read for the selected file or explicit refresh. Visibility is tied
    // to the request, so pending reads cannot display the previous live code.
    void call<unknown>("validation.source", { projectId, runId, path })
      .then((raw) => {
        if (!active) return;
        const source = exactSourceReceipt(path, snapshotId, raw);
        remember({
          scope,
          source: {
            path: source.path,
            snapshotId: source.snapshotId,
            sha256: source.sha256,
            historical: source.historical,
          },
        });
        observe({ request, scope, source });
      })
      .catch((error: unknown) => {
        if (active) observe({ request, scope, problem: errorMessage(error) });
      });
    return () => {
      active = false;
    };
  }, [path, request, projectId, runId, snapshotId, scope]);

  const sources = { author: "流程作者", runtime: "运行时报告", ai: "AI 推断" };
  return (
    <section className="validation-source">
      <h3>相关代码、场景与资源</h3>
      {references.length ? (
        <ul>
          {references.map((ref, i) => (
            <li key={`${ref.path}:${i}`}>
              <button onClick={() => setPath(ref.path)}>{ref.path}</button>
              <small>
                {sources[ref.source]} {ref.node && ` · 节点 ${ref.node}`}{" "}
                {ref.symbol && ` · 符号 ${ref.symbol}`}
              </small>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">此采集点没有精确引用，可查看运行快照中的文件。</p>
      )}
      <Field label="快照文件">
        <select
          value={relative(path)}
          onChange={(e) => setPath(e.target.value)}
        >
          <option value="">选择历史文件</option>
          {run.sourcePaths?.map((p) => (
            <option key={p}>{p}</option>
          ))}
        </select>
      </Field>
      {path && <button onClick={refresh}>刷新当前文件对照</button>}
      {path && pending && <p role="status">正在读取源码，当前内容暂未核对。</p>}
      {problem && (
        <p className="validation-error" role="alert">
          当前源码无法核对：{problem}
        </p>
      )}
      {historical && (
        <>
          <p className="muted">
            {historical.path} · 历史快照 {historical.snapshotId.slice(0, 10)}
            {current &&
              (current.current === null
                ? " · 上次未读取到当前文件"
                : current.current === current.historical
                  ? " · 上次读取时内容相同"
                  : " · 上次读取时内容已变化")}
          </p>
          <div className="validation-source-grid">
            <section>
              <h4>{current ? "画面对应的历史代码" : "上次核对的历史代码"}</h4>
              <pre>{historical.historical}</pre>
            </section>
            {current && (
              <section>
                <h4>当前代码（上次读取）</h4>
                <pre>
                  {current.current ??
                    "上次未读取到当前文件：可能不存在、过大或非 UTF-8 文本。"}
                </pre>
              </section>
            )}
          </div>
        </>
      )}
    </section>
  );
}
