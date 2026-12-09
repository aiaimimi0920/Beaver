import {
  useCallback,
  useLayoutEffect,
  useRef,
  useState,
  type PointerEvent,
} from "react";
import type {
  AssetAnnotation,
  AssetReference,
  Point,
} from "../../shared/asset-task";
import { assetUrl } from "../api";
import { AnnotationOverlay } from "./AnnotationOverlay";
import { ReferenceAnnotationPreview } from "./reference-annotation-preview";
import { imagePoint } from "./preview-controls";
import { shouldCommitReferenceAnnotation } from "./reference-annotation-gesture";

const tools = { box: "框选", arrow: "箭头", brush: "画笔" } as const;

interface AnnotationDrag {
  pointerId: number;
  surface: HTMLDivElement;
  mark: AssetAnnotation;
  visibility?: ResizeObserver;
}

export function ReferenceEditor({
  taskId,
  reference,
  annotations,
  change,
  locked = false,
  clear,
}: {
  taskId: string;
  reference: AssetReference;
  annotations: AssetAnnotation[];
  change: (marks: AssetAnnotation[]) => void;
  locked?: boolean;
  clear?: () => void;
}) {
  const [tool, setTool] = useState<AssetAnnotation["kind"]>("box");
  const draftLayer = useRef<SVGGElement>(null);
  const [preview] = useState(
    () => new ReferenceAnnotationPreview(() => draftLayer.current),
  );
  const [error, setError] = useState("");
  const drag = useRef<AnnotationDrag | null>(null);
  const { frame, pick } = reference;
  const count = annotations.reduce((sum, mark) => sum + mark.points.length, 0);
  const stop = useCallback(
    (pointerId?: number) => {
      const active = drag.current;
      if (
        !active ||
        (pointerId !== undefined && active.pointerId !== pointerId)
      )
        return false;
      drag.current = null;
      active.visibility?.disconnect();
      preview.clear();
      if (active.surface.hasPointerCapture(active.pointerId))
        active.surface.releasePointerCapture(active.pointerId);
      return true;
    },
    [preview],
  );
  useLayoutEffect(() => {
    preview.clear();
    if (locked) return;
    const onEscape = (event: KeyboardEvent) => {
      if (
        event.key !== "Escape" ||
        event.defaultPrevented ||
        event.isComposing ||
        event.keyCode === 229 ||
        !stop()
      )
        return;
      event.preventDefault();
      event.stopPropagation();
    };
    const onBlur = () => stop();
    const onVisibilityChange = () => {
      if (document.hidden) stop();
    };
    window.addEventListener("keydown", onEscape, true);
    window.addEventListener("blur", onBlur);
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      window.removeEventListener("keydown", onEscape, true);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      stop();
    };
  }, [
    frame.id,
    locked,
    preview,
    reference.id,
    reference.projectId,
    reference.sha256,
    stop,
    taskId,
  ]);

  const point = (event: PointerEvent<HTMLDivElement>): Point | null =>
    imagePoint(
      event.currentTarget.getBoundingClientRect(),
      frame.width,
      frame.height,
      event.clientX,
      event.clientY,
    );
  const updateStroke = (event: PointerEvent<HTMLDivElement>) => {
    const active = drag.current;
    if (
      !active ||
      locked ||
      active.pointerId !== event.pointerId ||
      active.surface !== event.currentTarget
    )
      return;
    const p = point(event);
    if (!p) return;
    const { mark } = active;
    if (mark.kind === "brush") {
      if (mark.points.length + count >= 4096) return;
      const last = mark.points[mark.points.length - 1];
      if (
        last &&
        Math.hypot(
          (p[0] - last[0]) * frame.width,
          (p[1] - last[1]) * frame.height,
        ) < 2
      )
        return;
      mark.points.push(p);
    } else mark.points[1] = p;
    return mark;
  };
  return (
    <section className="asset-reference" aria-label="固定参考画面">
      <header>
        <strong>固定参考画面</strong>
        {!locked && clear && <button onClick={clear}>移除参考</button>}
      </header>
      <p className="asset-caption">
        {frame.width} × {frame.height} · 场景版本 {frame.sceneRevision} ·{" "}
        {new Date(frame.capturedAt).toLocaleTimeString()}
      </p>
      {!locked && (
        <div className="asset-toolbar" role="group" aria-label="标注工具">
          {Object.entries(tools).map(([value, label]) => (
            <button
              key={value}
              aria-pressed={tool === value}
              onClick={() => setTool(value as AssetAnnotation["kind"])}
            >
              {label}
            </button>
          ))}
          <button
            disabled={!annotations.length}
            onClick={() => change(annotations.slice(0, -1))}
          >
            撤销标注
          </button>
        </div>
      )}
      <div
        className={`asset-reference-canvas${locked ? " is-locked" : ""}`}
        onPointerDown={(event) => {
          if (
            locked ||
            drag.current ||
            !event.isPrimary ||
            event.button !== 0 ||
            annotations.length >= 64 ||
            count > 4094
          )
            return;
          const p = point(event);
          if (!p) return;
          event.preventDefault();
          const surface = event.currentTarget;
          try {
            surface.setPointerCapture(event.pointerId);
          } catch {
            return;
          }
          if (!surface.hasPointerCapture(event.pointerId)) return;
          const mark: AssetAnnotation = { kind: tool, points: [p, p] };
          const active: AnnotationDrag = {
            surface,
            pointerId: event.pointerId,
            mark,
          };
          const visibility = new ResizeObserver(([entry]) => {
            if (
              drag.current === active &&
              entry &&
              (entry.contentRect.width <= 0 || entry.contentRect.height <= 0)
            )
              stop(active.pointerId);
          });
          active.visibility = visibility;
          drag.current = active;
          visibility.observe(surface);
          preview.draw(mark, frame.width, frame.height);
        }}
        onPointerMove={(event) => {
          const mark = updateStroke(event);
          if (mark) preview.draw(mark, frame.width, frame.height);
        }}
        onPointerCancel={(event) => stop(event.pointerId)}
        onLostPointerCapture={(event) => stop(event.pointerId)}
        onPointerUp={(event) => {
          const active = drag.current;
          if (
            !active ||
            active.pointerId !== event.pointerId ||
            active.surface !== event.currentTarget
          )
            return;
          if (active.surface.getClientRects().length === 0) {
            stop(event.pointerId);
            return;
          }
          updateStroke(event);
          const { mark } = active;
          stop(event.pointerId);
          if (
            !locked &&
            shouldCommitReferenceAnnotation(mark, frame.width, frame.height)
          )
            change([...annotations, mark]);
        }}
      >
        <img
          src={assetUrl("asset-task", `${taskId}/references/${reference.id}`)}
          draggable={false}
          alt="提交反馈所依据的固定截图"
          onError={() => setError("参考画面已不可读，请重新定格。")}
          onLoad={() => setError("")}
        />
        <AnnotationOverlay
          width={frame.width}
          height={frame.height}
          pick={pick}
          annotations={annotations}
          draftLayer={draftLayer}
        />
      </div>
      {error && <p role="alert">{error}</p>}
      {pick && (
        <p className="asset-caption">
          几何命中：{pick.objectName} · 局部 (
          {pick.local.map((n) => n.toFixed(3)).join(", ")})。部位含义由 AI
          结合画面核对。
        </p>
      )}
      {!locked && (
        <p className="asset-caption">
          标注只作用于这张截图；实时观察继续更新。拖动时按 Esc 取消。
          {annotations.length} / 64 处标注。
        </p>
      )}
    </section>
  );
}
