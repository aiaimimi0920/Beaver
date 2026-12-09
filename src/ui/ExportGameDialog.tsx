import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { call, type Run } from "./api";
import { Dialog, Field } from "./components";
import { useNotify } from "./Notifications";
import { errorMessage } from "./notification-state";
import { ReleaseStatus } from "./validation/ReleaseStatus";
import {
  lastReleaseCheck,
  useFormalReleaseRead,
} from "./validation/formal-release-read";
import { perform, useValidationMutation } from "./validation/useValidation";

const noPreviousCandidateRefresh = () => {};

export function ExportGameDialog({
  projectId,
  initialReleaseId,
  busy,
  run,
  close,
  openRun,
}: {
  projectId: string;
  initialReleaseId?: string;
  busy: boolean;
  run: Run;
  close: () => void;
  openRun: (id: string) => void;
}) {
  const notify = useNotify();
  const [presets, setPresets] = useState<string[]>([]);
  const [preset, setPreset] = useState("");
  const [destination, setDestination] = useState("");
  const [loading, setLoading] = useState(true);
  const [preparingTemplates, setPreparingTemplates] = useState(false);
  const [purpose, setPurpose] = useState<"internal" | "formal">(
    initialReleaseId ? "formal" : "internal",
  );
  const [releaseId, setReleaseId] = useState(initialReleaseId);
  const activeExport = useRef<symbol | null>(null);
  useLayoutEffect(
    () => () => {
      activeExport.current = null;
    },
    [projectId, releaseId, purpose],
  );
  const locked = purpose === "formal" && Boolean(releaseId);
  const { state: candidate, refresh } = useFormalReleaseRead(
    projectId,
    locked ? releaseId : undefined,
  );
  const check = candidate.kind === "ready" ? candidate.check : undefined;
  const last = lastReleaseCheck(candidate);
  // Starting a new candidate returns its ID. Its own read replaces the old one.
  const { mutate, busy: mutating } = useValidationMutation(
    projectId,
    noPreviousCandidateRefresh,
  );
  const working = busy || mutating;
  const native = "__TAURI__" in window;
  const exportPreset = locked ? (last?.preset ?? "") : preset;
  const canStart =
    !working && !loading && Boolean(exportPreset) && (!locked || !!check);
  const canExport =
    !working &&
    Boolean(exportPreset && destination.trim()) &&
    (purpose === "internal" || Boolean(check?.ready && !check.integrityError));
  useEffect(() => {
    let alive = true;
    void call<string[]>("game.presets", { id: projectId })
      .then((list) => {
        if (!alive) return;
        setPresets(list);
        setPreset(list[0] ?? "");
      })
      .catch((error: unknown) => {
        if (alive) notify({ tone: "error", text: errorMessage(error) });
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [projectId, notify]);
  function prepareTemplates(importArchive: boolean) {
    setPreparingTemplates(true);
    void run(async () => {
      try {
        const result = await call(
          importArchive ? "game.importTemplates" : "game.prepareTemplates",
        );
        if (result)
          notify({ tone: "success", text: "Windows x86_64 导出模板已就绪" });
      } finally {
        setPreparingTemplates(false);
      }
    });
  }
  return (
    <Dialog
      title="导出可运行游戏"
      className="validation-export-dialog"
      close={close}
    >
      <div className="tools-toolbar">
        <button
          disabled={working}
          title="优先校验并复用编辑器旁的本地配套模板；官方稳定版无本地配套时下载并校验模板包（可能超过 1 GB）"
          onClick={() => prepareTemplates(false)}
        >
          {preparingTemplates ? "准备模板中…" : "准备 Windows 模板"}
        </button>
        <button
          disabled={working}
          title="仅导入你信任的、与当前引擎版本匹配的 TPZ；不会覆盖已有模板"
          onClick={() => prepareTemplates(true)}
        >
          导入模板包
        </button>
        {preparingTemplates && (
          <button onClick={() => void run(() => call("game.cancelTemplates"))}>
            停止准备模板
          </button>
        )}
      </div>
      <Field label="导出用途">
        <select
          value={purpose}
          disabled={working}
          onChange={(e) => setPurpose(e.target.value as "internal" | "formal")}
        >
          <option value="internal">内部开发 / 调试验证</option>
          <option value="formal">游戏正式发布</option>
        </select>
      </Field>
      {purpose === "internal" && (
        <p className="validation-notice">
          导出当前项目供内部验证，不要求画面与代码全部通过；产物记录为内部导出，不代表正式验收。
        </p>
      )}
      {!loading && !presets.length && !locked && (
        <div className="warning-box">
          项目没有导出预设。请给 Codex 发出“配置当前系统的导出预设”任务。
        </div>
      )}
      <Field label="导出预设">
        <select
          value={exportPreset}
          disabled={working || loading || locked}
          onChange={(e) => setPreset(e.target.value)}
        >
          {locked && !last && (
            <option value="">
              {candidate.kind === "error"
                ? "固定预设尚未核验"
                : "正在读取固定预设…"}
            </option>
          )}
          {!locked && loading && <option value="">正在读取…</option>}
          {exportPreset && !presets.includes(exportPreset) && (
            <option>{exportPreset}</option>
          )}
          {presets.map((p) => (
            <option key={p}>{p}</option>
          ))}
        </select>
      </Field>
      {purpose === "formal" && (
        <section className="validation-formal-export">
          <p>
            正式发布先固定代码、资源、流程及项目的画面诊断开关，再生成本次新结果。只有该候选的必需检查全部通过才允许导出。
          </p>
          <div className="validation-toolbar">
            <button
              disabled={!canStart}
              onClick={() => {
                if (canStart)
                  perform(
                    mutate<{ id: string }>("validation.release.start", {
                      preset: exportPreset,
                    }).then((value) => setReleaseId(value.id)),
                  );
              }}
            >
              {releaseId
                ? "以当前项目建立新候选并重新诊断"
                : "建立发布候选并开始诊断"}
            </button>
            {releaseId && (
              <button
                disabled={working}
                onClick={() => {
                  if (last) setPreset(last.preset);
                  setReleaseId(undefined);
                }}
              >
                选择其他导出预设
              </button>
            )}
            {releaseId && <button onClick={refresh}>刷新诊断</button>}
          </div>
          {candidate.kind === "error" && (
            <p className="validation-error" role="alert">
              {candidate.message} 请刷新诊断，或明确选择其他导出预设。
            </p>
          )}
          {locked && candidate.kind === "reading" && (
            <p role="status">正在读取固定候选…</p>
          )}
          {last && !check && (
            <p className="muted">
              上次候选：{last.preset} · <code>{last.snapshotId}</code>
              。仅供参考， 本次尚未核验，不能导出或按此预设重建。
            </p>
          )}
          {check && (
            <ReleaseStatus
              check={check}
              openRun={(id) => {
                close();
                openRun(id);
              }}
            />
          )}
        </section>
      )}
      <Field label="输出父目录（项目外）">
        <div className="input-action">
          <input
            value={destination}
            onChange={(e) => setDestination(e.target.value)}
          />
          <button
            onClick={() =>
              void run(async () => {
                const p = await call<string | null>("chooseDirectory");
                if (p) setDestination(p);
              })
            }
          >
            选择
          </button>
        </div>
      </Field>
      <footer>
        <button onClick={close}>取消</button>
        <button
          disabled={working}
          title={native ? "选择本项目已记录的导出目录" : undefined}
          onClick={() =>
            void run(async () => {
              const directory = await call<string | null>("chooseDirectory");
              if (!directory) return;
              const result = await call<{ files: number }>(
                "game.verifyExport",
                { path: directory, ...(native ? { projectId } : {}) },
              );
              notify({
                tone: "success",
                text: `导出包完整性校验通过：${result.files} 个文件；不代表运行或玩法验收。`,
              });
            })
          }
        >
          {native ? "校验本项目导出" : "校验已有导出"}
        </button>
        <button
          className="primary"
          disabled={!canExport}
          onClick={() => {
            if (!canExport) return;
            void run(async () => {
              const request = Symbol();
              activeExport.current = request;
              const result = await call<{
                path: string;
                bundleVerified?: boolean;
                runtimeVerified?: boolean;
                startupCaseWarning?: string;
              }>("game.export", {
                id: projectId,
                preset: exportPreset,
                destination,
                purpose,
                ...(purpose === "formal" && check
                  ? {
                      releaseCheckId: check.id,
                      snapshotId: check.snapshotId,
                      scopeId: check.scopeId,
                    }
                  : {}),
              });
              if (activeExport.current !== request) return;
              activeExport.current = null;
              const completed = `${purpose === "formal" ? "正式游戏" : "内部验证"}导出完成：${result.path}`;
              const warning =
                purpose === "formal" &&
                result.bundleVerified === true &&
                result.runtimeVerified === false
                  ? result.startupCaseWarning
                  : undefined;
              notify({
                tone: warning ? "warning" : "success",
                text: warning ? `${completed}。${warning}` : completed,
              });
              close();
            });
          }}
        >
          {purpose === "formal" ? "导出已检查的固定候选" : "生成内部验证程序"}
        </button>
      </footer>
    </Dialog>
  );
}
