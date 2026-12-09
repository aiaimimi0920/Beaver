import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { call } from "../api";
import { PreviewFrameRegions } from "./PreviewFrameRegions";
import type { PreviewSelection } from "../../shared/preview-selection";
import {
  LiveScenePreview as Session,
  type CameraView,
  initialCamera,
  resolutions,
} from "./live-scene-preview";

export function submitLiveCameraIntent(
  session: Pick<Session, "getSnapshot" | "setCamera">,
  current: CameraView,
  view: CameraView,
  source: "gesture" | "reset" = "gesture",
): CameraView {
  if (
    source === "gesture" &&
    view.yaw === current.yaw &&
    view.pitch === current.pitch &&
    view.panX === current.panX &&
    view.panY === current.panY &&
    view.zoom === current.zoom
  )
    return current;
  const revision = session.getSnapshot().revision;
  session.setCamera(view);
  return session.getSnapshot().revision === revision ? current : view;
}

type SceneWheel = Pick<
  WheelEvent,
  | "altKey"
  | "cancelable"
  | "ctrlKey"
  | "defaultPrevented"
  | "deltaX"
  | "deltaY"
  | "metaKey"
  | "preventDefault"
  | "shiftKey"
>;

export function acceptLiveCameraWheel(
  event: SceneWheel,
  session: Pick<Session, "getSnapshot" | "setCamera">,
  current: CameraView,
): CameraView {
  if (
    !event.cancelable ||
    event.defaultPrevented ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey ||
    !Number.isFinite(event.deltaY) ||
    Math.abs(event.deltaY) <= Math.abs(event.deltaX)
  )
    return current;
  const next = submitLiveCameraIntent(session, current, {
    ...current,
    zoom: Math.max(-4, Math.min(4, current.zoom + event.deltaY * 0.001)),
  });
  if (next !== current) event.preventDefault();
  return next;
}

export function LiveScenePreview({
  projectId,
  runId,
  snapshotId,
  engine = "Godot",
  visible = true,
  onClose,
  onSaved,
}: {
  projectId: string;
  runId: string;
  snapshotId: string;
  engine?: "Godot" | "Blender";
  visible?: boolean;
  onClose: () => void;
  onSaved?: () => void;
}) {
  const [session] = useState(
    () => new Session(projectId, runId, snapshotId, call),
  );
  const state = useSyncExternalStore(
    session.subscribe,
    session.getSnapshot,
    session.getSnapshot,
  );
  const camera = useRef(initialCamera());
  // React delegates wheel events passively. Only consume zoom over this image
  // when the current live session actually accepts a new camera revision.
  const wheelSurface = useCallback(
    (image: HTMLImageElement | null) => {
      if (!image || !visible) return;
      const wheel = (event: WheelEvent) => {
        if (!document.hidden)
          camera.current = acceptLiveCameraWheel(
            event,
            session,
            camera.current,
          );
      };
      image.addEventListener("wheel", wheel, { passive: false });
      return () => image.removeEventListener("wheel", wheel);
    },
    [session, visible],
  );
  const drag = useRef<{ x: number; y: number; pan: boolean } | null>(null);
  const [decodeError, setDecodeError] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [selection, setSelection] = useState<PreviewSelection>();
  useEffect(() => {
    setSelection(undefined);
  }, [state.revision]);
  useEffect(() => () => session.close(), [session]);
  useEffect(() => {
    if (!visible) return;
    const refresh = () => {
      if (!document.hidden) void session.refresh();
    };
    refresh();
    const timer = setInterval(refresh, 500);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [session, visible]);
  const frame = state.frame;
  const closing = state.closeStatus !== "idle";
  const clamp = (value: number, limit: number) =>
    Math.max(-limit, Math.min(limit, value));
  const applyCamera = (
    view: CameraView,
    source: "gesture" | "reset" = "gesture",
  ) => {
    camera.current = submitLiveCameraIntent(
      session,
      camera.current,
      view,
      source,
    );
  };
  return (
    <section aria-label={engine + " 交互预览"}>
      <p>
        左键拖动旋转，Shift + 拖动平移，滚轮缩放。使用冻结快照的独立 {engine}
        会话；
        {engine === "Blender"
          ? "按相机操作渲染静态场景，不播放动画。"
          : "需要场景中已有 Camera3D。"}
        隐藏后停止取帧，15 秒无读取自动关闭，不影响制作任务。
      </p>
      <button
        type="button"
        disabled={
          saving || state.pickPending || state.closeStatus === "pending"
        }
        onClick={() => {
          drag.current = null;
          void session.requestClose().then((confirmed) => {
            if (confirmed) onClose();
          });
        }}
      >
        {state.closeStatus === "pending"
          ? "正在关闭交互预览…"
          : state.closeStatus === "failed"
            ? "重试关闭交互预览"
            : "关闭交互预览"}
      </button>
      {state.closeStatus === "pending" && (
        <p role="status">正在等待当前预览会话收尾，尚未确认关闭。</p>
      )}
      {state.closeError && (
        <p role="alert">
          关闭尚未确认，已保留原会话身份。可重试关闭；不会关闭其他会话。
          {state.closeError}
        </p>
      )}
      <button
        type="button"
        disabled={
          saving ||
          closing ||
          state.pickPending ||
          state.status !== "ready" ||
          !frame ||
          frame.revision !== state.revision
        }
        onClick={() => {
          setSaving(true);
          void session
            .capture(selection)
            .then(() => {
              setSaveError("");
              onSaved?.();
            })
            .catch((error: unknown) => setSaveError(String(error)))
            .finally(() => setSaving(false));
        }}
      >
        {saving ? "保存中" : saveError ? "重试保存交互帧" : "捕获并保存一帧"}
      </button>
      {saveError && <p role="alert">{saveError}</p>}
      <button
        type="button"
        disabled={
          state.capturePending ||
          closing ||
          state.pickPending ||
          state.status !== "ready" ||
          !frame ||
          frame.revision !== state.revision
        }
        onClick={() => {
          drag.current = null;
          session.setFrozen(!state.frozen);
        }}
      >
        {state.frozen ? "恢复实时预览" : "冻结预览画面"}
      </button>
      <button
        type="button"
        disabled={closing || state.status !== "ready" || state.frozen}
        onClick={() => applyCamera(initialCamera(), "reset")}
      >
        重置相机
      </button>
      <label>
        预览分辨率
        <select
          aria-label="预览分辨率"
          value={state.resolution ?? ""}
          disabled={closing || state.status !== "ready" || state.frozen}
          onChange={(event) =>
            session.setResolution(
              event.target.value as keyof typeof resolutions,
            )
          }
        >
          {!state.resolution && (
            <option value="">
              {frame ? `${frame.width} × ${frame.height}` : "等待实际帧"}
            </option>
          )}
          {Object.keys(resolutions).map((key) => (
            <option key={key} value={key}>
              {key}
            </option>
          ))}
        </select>
      </label>
      <p role="status">
        {state.status} ·{" "}
        {frame && frame.revision < state.revision
          ? "更新视角或分辨率中（保留上一帧）"
          : frame?.frozen
            ? "已冻结，可保存原帧"
            : "当前视角"}
      </p>
      {(state.error || decodeError) && (
        <p role="alert">{state.error || decodeError}</p>
      )}
      {frame?.frozen && frame.revision === state.revision ? (
        <PreviewFrameRegions
          key={frame.sha256 + ":" + frame.sequence}
          frame={frame}
          selection={selection}
          onChange={setSelection}
          onPick={
            frame.picking?.capability === "frozen-static-mesh-ray"
              ? (point, rectangle) => session.pick(point, rectangle)
              : undefined
          }
          disabled={
            closing || saving || state.capturePending || state.pickPending
          }
        />
      ) : (
        frame && (
          <img
            src={frame.dataUrl}
            ref={wheelSurface}
            alt={engine + " 实时冻结场景"}
            draggable={false}
            style={{ maxWidth: "100%", touchAction: "none", cursor: "grab" }}
            onLoad={(event) =>
              setDecodeError(
                event.currentTarget.naturalWidth === frame.width &&
                  event.currentTarget.naturalHeight === frame.height
                  ? ""
                  : "PREVIEW_FRAME_DIMENSIONS",
              )
            }
            onError={() => setDecodeError("PREVIEW_FRAME_DECODE_FAILED")}
            onPointerDown={(event) => {
              if (
                event.button !== 0 ||
                closing ||
                state.status !== "ready" ||
                state.frozen
              )
                return;
              event.currentTarget.setPointerCapture(event.pointerId);
              drag.current = {
                x: event.clientX,
                y: event.clientY,
                pan: event.shiftKey,
              };
            }}
            onPointerMove={(event) => {
              const previous = drag.current;
              if (!previous || closing || state.frozen) return;
              const bounds = event.currentTarget.getBoundingClientRect();
              if (!bounds.width || !bounds.height) return;
              const dx = (event.clientX - previous.x) / bounds.width;
              const dy = (event.clientY - previous.y) / bounds.height;
              const view = { ...camera.current };
              if (previous.pan) {
                view.panX = clamp(view.panX - dx, 10);
                view.panY = clamp(view.panY + dy, 10);
              } else {
                view.yaw = clamp(view.yaw - dx * 180, 360);
                view.pitch = clamp(view.pitch - dy * 180, 85);
              }
              drag.current = {
                ...previous,
                x: event.clientX,
                y: event.clientY,
              };
              applyCamera(view);
            }}
            onPointerUp={(event) => {
              drag.current = null;
              event.currentTarget.releasePointerCapture(event.pointerId);
            }}
            onPointerCancel={() => {
              drag.current = null;
            }}
            onLostPointerCapture={() => {
              drag.current = null;
            }}
          />
        )
      )}
      {frame && (
        <p style={{ overflowWrap: "anywhere" }}>
          {frame.width} × {frame.height} · 帧 {frame.sequence} · 视角{" "}
          {frame.revision} · {engine} {frame.engine}
          <br />
          快照 {snapshotId} · 图像 SHA-256 {frame.sha256}
        </p>
      )}
      <p>
        {engine === "Blender"
          ? "冻结保留确认帧并锁定相机；点选和穿透框选使用原帧静态网格，跳过修改器、形态键和实例。对象身份使用 /objects/ 转义名称，历史拓扑需重新定位。"
          : "冻结暂停 SceneTree 并保留确认帧；自定义线程和忽略暂停的脚本不保证停止。点选使用渲染帧边界复制的静态网格，不查询之后的实时场景。"}
        交互画面不计入验收；版本编号存档可附加到发布后任务，尝试输出编号存档可在候选反馈中用于本轮返工或后续中修。
      </p>
    </section>
  );
}
