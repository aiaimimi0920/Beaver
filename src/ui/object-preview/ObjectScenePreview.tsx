import { useEffect, useState, useSyncExternalStore } from "react";
import { assetUrl, call } from "../api";
import { LiveScenePreview } from "./LiveScenePreview";
import { SavedPreviewFrames } from "./SavedPreviewFrames";
import {
  ObjectScenePreview as Session,
  scenePreviewKind,
  type SceneTarget,
  type PreviewResolution,
} from "./object-scene-preview";

export function ObjectScenePreview({
  target,
  visible = true,
}: {
  target: SceneTarget;
  visible?: boolean;
}) {
  if (!scenePreviewKind(target.path)) return null;
  return (
    <FrozenPreview
      key={JSON.stringify(target)}
      target={target}
      visible={visible}
    />
  );
}

function FrozenPreview({
  target,
  visible,
}: {
  target: SceneTarget;
  visible: boolean;
}) {
  const [session] = useState(() => new Session(target, call));
  return <ObjectScenePreviewContent session={session} visible={visible} />;
}

export function ObjectScenePreviewContent({
  session,
  visible = true,
}: {
  session: Session;
  visible?: boolean;
}) {
  const { target, kind } = session;
  const blender = kind === "blender";
  const staticModel = kind === "static-model";
  const engine = blender ? "Blender" : "Godot";
  const [interactive, setInteractive] = useState(false);
  const [savedCapture, setSavedCapture] = useState<{
    scope: string;
    revision: number;
  }>();
  const state = useSyncExternalStore(
    session.subscribe,
    session.getSnapshot,
    session.getSnapshot,
  );
  const activeRun = state.result?.run;
  const active =
    !!activeRun && ["queued", "running"].includes(activeRun.status);
  useEffect(() => () => session.close(), [session]);
  useEffect(() => {
    if (!visible) return;
    void session.refreshIfIdle();
    const refresh = () => {
      if (!document.hidden) void session.refreshIfIdle();
    };
    document.addEventListener("visibilitychange", refresh);
    return () => document.removeEventListener("visibilitychange", refresh);
  }, [session, visible]);
  useEffect(() => {
    if (!active || !visible) return;
    const timer = setInterval(() => {
      if (!document.hidden) void session.refreshIfIdle();
    }, 1000);
    return () => clearInterval(timer);
  }, [active, session, visible]);
  // Avoid displaying an earlier image while the model's current evidence is unreadable.
  const result = staticModel && state.error ? null : state.result;
  const run = result?.run;
  const sceneScope =
    run && JSON.stringify([run.projectId, run.id, run.snapshotId]);
  const showCapture = () => {
    const current = session.getSnapshot().result?.run;
    if (
      !run ||
      !sceneScope ||
      current?.status !== "completed" ||
      current.projectId !== run.projectId ||
      current.id !== run.id ||
      current.snapshotId !== run.snapshotId
    )
      return;
    setSavedCapture((previous) => ({
      scope: sceneScope,
      revision: previous?.scope === sceneScope ? previous.revision + 1 : 1,
    }));
  };
  const image = run?.evidence.find((item) => item.kind === "image");
  const visibleImage =
    (!staticModel || run?.status === "completed") && !result?.integrityError
      ? image
      : undefined;
  if (!kind) return null;
  return (
    <section
      aria-label={staticModel ? "静态模型预览" : engine + " 冻结场景预览"}
    >
      <h4>
        {staticModel ? "静态模型预览" : engine + " 场景"}：{target.path}
      </h4>
      <p>
        {staticModel
          ? "从冻结的 GLB/glTF 和快照内的依赖生成一张图像，不读取当前项目、不执行项目脚本。不支持交互或编号存档，不作为视觉验收。"
          : blender
            ? "使用冻结 .blend 和依赖生成 Blender 实体预览（Workbench），显示几何与材质基础色；不呈现最终节点材质和灯光。保留场景相机，无相机时按网格边界生成观察相机。禁用脚本自动执行；缺失或快照外依赖会报错。完成后可打开交互相机并保存编号图像标注。"
            : "运行冻结场景及快照内依赖，按所选分辨率采集图像。完成后可打开独立交互相机。可信脚本会执行，工作副本隔离不提供操作系统沙箱。"}
      </p>
      <label>
        下次渲染分辨率
        <select
          value={state.resolution}
          disabled={state.busy || active || state.retryPending}
          onChange={(event) =>
            session.setResolution(event.target.value as PreviewResolution)
          }
        >
          <option value="540p">960 × 540</option>
          <option value="720p">1280 × 720</option>
          <option value="1080p">1920 × 1080</option>
        </select>
      </label>
      {state.retryPending && <p>请求结果尚未确认；重试保留原分辨率。</p>}
      <button
        type="button"
        disabled={state.busy || active}
        onClick={() => void session.render()}
      >
        {state.retryPending
          ? "重试原渲染请求"
          : staticModel
            ? "生成静态模型预览"
            : "渲染冻结场景"}
      </button>
      {active && (
        <button
          type="button"
          disabled={state.busy}
          onClick={() => void session.cancel()}
        >
          取消渲染
        </button>
      )}
      <button
        type="button"
        disabled={state.busy}
        onClick={() => void session.refresh()}
      >
        刷新结果
      </button>
      {staticModel && state.busy && !run && (
        <p role="status">正在请求静态模型预览…</p>
      )}
      {(state.renderError || state.error) && (
        <div role="alert">
          {state.renderError && <p>原渲染请求：{state.renderError}</p>}
          {state.error && state.error !== state.renderError && (
            <p>{state.error}</p>
          )}
        </div>
      )}
      {!staticModel &&
        run?.status === "completed" &&
        !result?.integrityError &&
        (interactive ? (
          <LiveScenePreview
            key={"live:" + sceneScope}
            projectId={target.projectId}
            runId={run.id}
            snapshotId={run.snapshotId}
            engine={engine}
            visible={visible}
            onSaved={showCapture}
            onClose={() => setInteractive(false)}
          />
        ) : (
          <button type="button" onClick={() => setInteractive(true)}>
            打开交互预览
          </button>
        ))}
      {run && (
        <>
          <p role="status">
            {run.status}
            {run.phase !== run.status && ` · ${run.phase}`}
          </p>
          {run.error && <p role="alert">{run.error}</p>}
          {result?.integrityError && (
            <p role="alert">{result.integrityError}</p>
          )}
          {visibleImage && (
            <PreviewStillImage
              key={JSON.stringify([
                run.projectId,
                run.id,
                run.snapshotId,
                visibleImage.id,
                visibleImage.sha256,
                result?.resolution,
              ])}
              runId={run.id}
              evidenceId={visibleImage.id}
              label={`${staticModel ? "静态模型预览" : engine + " 冻结场景"} ${target.path}`}
              resolution={result?.resolution}
            />
          )}
          <p style={{ overflowWrap: "anywhere" }}>
            {"attemptId" in target
              ? `运行 ${target.runId} · 尝试 ${target.attemptId} · ${target.checkpoint === "input" ? "输入" : "输出"}`
              : `版本 ${target.versionId}`}{" "}
            · {staticModel ? "模型" : "场景"} SHA-256 {target.sha256}
            <br />
            已保存尺寸{" "}
            {result?.resolution
              ? `${result.resolution.width} × ${result.resolution.height}`
              : "未知"}{" "}
            · 快照 {run.snapshotId} · {staticModel ? "静态渲染器" : engine}{" "}
            {run.engineVersion || "等待启动"} · {run.runnerVersion}
            <br />
            采集时间 {run.finishedAt || "尚未完成"} · 图像 SHA-256{" "}
            {(staticModel ? visibleImage : image)?.sha256 || "尚未采集"}
            {staticModel && result && (
              <>
                <br />
                冻结来源 SHA-256 {result.sourceDigest}
              </>
            )}
          </p>
          <p>
            {staticModel
              ? "自动构图和灯光只用于查看静态模型，不验证动画或材质还原。"
              : blender
                ? "使用冻结 Blender 场景，仅接受快照内依赖的渲染结果。"
                : result?.projectConfig === "frozen"
                  ? "使用冻结项目配置。"
                  : "快照未包含 project.godot，使用最小预览配置；不读取当前项目配置。"}
            此图像仅用于预览，不计入验收。离开页面不会取消后台渲染；重新打开可恢复结果。
          </p>
        </>
      )}
      {!staticModel && run?.status === "completed" && (
        <SavedPreviewFrames
          key={"saved:" + sceneScope}
          target={target}
          runId={run.id}
          snapshotId={run.snapshotId}
          visible={visible}
          refresh={
            savedCapture && savedCapture.scope === sceneScope
              ? savedCapture.revision
              : 0
          }
        />
      )}
    </section>
  );
}

function PreviewStillImage({
  runId,
  evidenceId,
  label,
  resolution,
}: {
  runId: string;
  evidenceId: string;
  label: string;
  resolution?: { width: number; height: number };
}) {
  const [retry, setRetry] = useState(0);
  const [error, setError] = useState("");
  if (error)
    return (
      <div>
        <p role="alert">{error} 可重读已保存的同一张预览图，不会重新渲染。</p>
        <button
          type="button"
          onClick={() => {
            setError("");
            setRetry((value) => value + 1);
          }}
        >
          重读此预览图
        </button>
      </div>
    );
  return (
    <img
      // Only bypass the browser response cache after an explicit retry. The
      // native handler still reads and verifies the original evidence path.
      src={assetUrl(
        "validation",
        `${runId}/${evidenceId}`,
        retry ? String(retry) : "",
      )}
      alt={label}
      style={{ maxWidth: "100%" }}
      onError={() => setError("无法读取或解码冻结预览图。")}
      onLoad={(event) => {
        const { naturalWidth, naturalHeight } = event.currentTarget;
        if (
          resolution &&
          (naturalWidth !== resolution.width ||
            naturalHeight !== resolution.height)
        )
          setError("冻结预览图尺寸与回执不一致。");
      }}
    />
  );
}
