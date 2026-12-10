import { memo, useLayoutEffect, useRef, useState } from "react";
import { assetUrl } from "../api";
import { Field } from "../components";
import { Icon } from "../Icon";
import { imagePointer } from "../object-preview/preview-region-gesture";
import {
  guardEvidencePlayback,
  pairedBaselineKeyframeTime,
} from "./evidence-playback";
import type { Evidence, Selection, ValidationRun } from "./types";
import type { Region } from "./flow";

// Playback position changes do not require reformatting the recorded state.
const EvidenceStateDetails = memo(function EvidenceStateDetails({
  state,
}: {
  state: unknown;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>本画面的状态与事件</summary>
      {open && <pre>{JSON.stringify(state, null, 2)}</pre>}
    </details>
  );
});

function Media({
  runId,
  item,
  active,
  videoRef,
  seek,
}: {
  runId: string;
  item: Evidence;
  active: boolean;
  videoRef?: React.RefObject<HTMLVideoElement | null>;
  seek?: (time: number) => void;
}) {
  const [error, setError] = useState(false);
  const url = assetUrl("validation", `${runId}/${item.id}`);
  const paneVideo = useRef<HTMLVideoElement>(null);
  const source = videoRef ?? paneVideo;
  useLayoutEffect(() => {
    const video = source.current;
    if (video)
      return guardEvidencePlayback(video, video.ownerDocument, active, seek);
  }, [source, url, item.kind, active, seek]);
  return (
    <>
      {item.kind === "video" ? (
        <video
          key={url}
          ref={source}
          controls
          preload="metadata"
          src={url}
          onTimeUpdate={(e) => {
            const video = e.currentTarget;
            if (
              active &&
              !video.ownerDocument.hidden &&
              source.current === video
            )
              seek?.(video.currentTime);
          }}
          onError={() => setError(true)}
        />
      ) : (
        <img
          src={url}
          alt={`采集点 ${item.point}`}
          title="棋盘格表示透明区域，仅用于预览，不改变原图。"
          draggable={false}
          onError={() => setError(true)}
        />
      )}
      {error && (
        <p className="validation-error">
          媒体无法读取，请检查证据完整性或重新运行。
        </p>
      )}
    </>
  );
}

type ScreenshotDrag = {
  pointer: number;
  scope: string;
  surface: HTMLDivElement;
  image: HTMLImageElement;
  bounds: DOMRect;
  from: { x: number; y: number };
};

function visibleScreenshot(surface: HTMLDivElement) {
  const image = surface.querySelector("img");
  return image?.complete && image.naturalWidth > 0 && image.naturalHeight > 0
    ? image
    : null;
}

function clearScreenshotDrag(ref: { current: ScreenshotDrag | null }) {
  const drag = ref.current;
  ref.current = null;
  if (drag?.surface.hasPointerCapture(drag.pointer))
    drag.surface.releasePointerCapture(drag.pointer);
}

function sameScreenshotBounds(a: DOMRect, b: DOMRect) {
  return (
    a.left === b.left &&
    a.top === b.top &&
    a.width === b.width &&
    a.height === b.height
  );
}

type ScreenshotPoint = { x: number; y: number };

export function evidenceRegion(
  from: ScreenshotPoint,
  to: ScreenshotPoint,
): Region | undefined {
  const { x, y } = from;
  if (
    ![x, y, to.x, to.y].every(Number.isFinite) ||
    x < 0 ||
    x > 1 ||
    y < 0 ||
    y > 1
  )
    return;
  const clamp = (value: number) => Math.max(0, Math.min(1, value));
  const endX = clamp(to.x),
    endY = clamp(to.y);
  const region: Region = [
    Math.min(x, endX),
    Math.min(y, endY),
    Math.abs(x - endX),
    Math.abs(y - endY),
  ];
  if (region[2] > 0.005 && region[3] > 0.005) return region;
}

export function EvidenceViewer({
  run,
  selection,
  active = true,
  change,
}: {
  run: ValidationRun;
  selection: Selection;
  active?: boolean;
  change: (value: Selection) => void;
}) {
  const item = run.evidence.find((e) => e.id === selection.evidenceId);
  const video = useRef<HTMLVideoElement>(null);
  const baselineVideo = useRef<HTMLVideoElement>(null);
  const start = useRef<ScreenshotDrag | null>(null);
  const [cursor, setCursor] = useState(0);
  const [annotate, setAnnotate] = useState(false);
  const [compare, setCompare] = useState(false);
  const screenshotScope = JSON.stringify([
    run.projectId,
    run.id,
    run.snapshotId,
    item?.id,
    item?.sha256,
  ]);
  const canAnnotate = active && annotate && item?.kind === "image";
  useLayoutEffect(
    () => () => clearScreenshotDrag(start),
    [screenshotScope, canAnnotate, compare],
  );
  const baseline = run.baseline;
  const previous = baseline?.run.evidence.find(
    (e) => e.point === item?.point && e.kind === item?.kind,
  );
  function select(evidence: Evidence) {
    change({
      evidenceId: evidence.id,
      ...(evidence.kind === "video"
        ? { range: [evidence.start, evidence.end] as [number, number] }
        : {}),
    });
    setCursor(evidence.start);
  }
  if (!run.evidence.length)
    return (
      <p className="validation-notice">
        尚未产生画面。运行中可从历史列表查看上次结果。
      </p>
    );
  return (
    <section className="validation-evidence">
      <Field label="采集点 / 视频">
        <select
          value={item?.id ?? ""}
          onChange={(e) => {
            const next = run.evidence.find((v) => v.id === e.target.value);
            if (next) select(next);
          }}
        >
          <option value="" disabled>
            选择画面
          </option>
          {run.evidence.map((e) => (
            <option key={e.id} value={e.id}>
              {e.kind === "video" ? "视频" : "截图"} · {e.point} ·{" "}
              {e.start.toFixed(2)} s
            </option>
          ))}
        </select>
      </Field>
      {item && (
        <>
          <div className="validation-toolbar">
            <button aria-pressed={compare} onClick={() => setCompare(!compare)}>
              <Icon name="layers" />
              基准对比
            </button>
            {item.kind === "image" && (
              <button
                aria-pressed={annotate}
                onClick={() => {
                  setAnnotate(!annotate);
                  clearScreenshotDrag(start);
                }}
              >
                <Icon name="maximize" />
                框选
              </button>
            )}
            {annotate && item.kind === "image" && (
              <span className="muted">
                拖动画面标记，再点击下方“反馈选中区域”
              </span>
            )}
            {selection.region && (
              <button
                onClick={() => change({ ...selection, region: undefined })}
              >
                清除框选
              </button>
            )}
          </div>
          <div
            className={`validation-media-grid${compare && previous ? " comparing" : ""}`}
          >
            <figure>
              <figcaption>本次画面 · {run.snapshotId.slice(0, 10)}</figcaption>
              <div
                className={
                  annotate
                    ? "validation-canvas annotating"
                    : "validation-canvas"
                }
                onPointerDown={(e) => {
                  if (!canAnnotate || e.button !== 0 || !e.isPrimary) return;
                  const previous = start.current;
                  if (previous?.surface.hasPointerCapture(previous.pointer))
                    return;
                  // Pending capture can disappear before lostpointercapture fires.
                  clearScreenshotDrag(start);
                  const surface = e.currentTarget;
                  const image = visibleScreenshot(surface);
                  if (!image) return;
                  const bounds = image.getBoundingClientRect();
                  const from = imagePointer(bounds, e.clientX, e.clientY);
                  if (
                    !from ||
                    from.x < 0 ||
                    from.x > 1 ||
                    from.y < 0 ||
                    from.y > 1
                  )
                    return;
                  try {
                    surface.setPointerCapture(e.pointerId);
                    if (!surface.hasPointerCapture(e.pointerId)) return;
                  } catch {
                    return;
                  }
                  start.current = {
                    pointer: e.pointerId,
                    scope: screenshotScope,
                    surface,
                    image,
                    bounds,
                    from,
                  };
                }}
                onPointerUp={(e) => {
                  const drag = start.current;
                  if (!drag || drag.pointer !== e.pointerId) return;
                  const captured = drag.surface.hasPointerCapture(drag.pointer);
                  clearScreenshotDrag(start);
                  if (
                    !captured ||
                    !canAnnotate ||
                    e.button !== 0 ||
                    drag.scope !== screenshotScope ||
                    drag.surface !== e.currentTarget ||
                    visibleScreenshot(drag.surface) !== drag.image
                  )
                    return;
                  const bounds = drag.image.getBoundingClientRect();
                  if (!sameScreenshotBounds(drag.bounds, bounds)) return;
                  const to = imagePointer(bounds, e.clientX, e.clientY);
                  const region = to && evidenceRegion(drag.from, to);
                  if (region) change({ ...selection, region });
                }}
                onPointerCancel={(e) => {
                  if (start.current?.pointer === e.pointerId)
                    clearScreenshotDrag(start);
                }}
                onLostPointerCapture={(e) => {
                  if (start.current?.pointer === e.pointerId)
                    clearScreenshotDrag(start);
                }}
              >
                <Media
                  key={screenshotScope}
                  runId={run.id}
                  item={item}
                  active={active}
                  videoRef={video}
                  seek={setCursor}
                />
                {selection.region && (
                  <span
                    className="validation-region"
                    style={{
                      left: `${selection.region[0] * 100}%`,
                      top: `${selection.region[1] * 100}%`,
                      width: `${selection.region[2] * 100}%`,
                      height: `${selection.region[3] * 100}%`,
                    }}
                  />
                )}
              </div>
            </figure>
            {compare && previous && baseline && (
              <figure>
                <figcaption>
                  用户认可 ·{" "}
                  {new Date(baseline.record.confirmedAt).toLocaleString()} ·{" "}
                  {baseline.record.snapshotId.slice(0, 10)}
                </figcaption>
                <Media
                  key={JSON.stringify([
                    baseline.run.id,
                    baseline.run.snapshotId,
                    previous.id,
                    previous.sha256,
                  ])}
                  runId={baseline.run.id}
                  item={previous}
                  active={active}
                  videoRef={baselineVideo}
                />
                {baseline.integrityError && (
                  <p className="validation-error">{baseline.integrityError}</p>
                )}
              </figure>
            )}
          </div>
          {compare && !previous && (
            <p className="validation-notice">
              {run.baselineError ??
                "没有可对应的用户认可画面；本次完整结果可由用户首次确认。"}
            </p>
          )}
          {item.kind === "video" && (
            <div className="validation-toolbar">
              <span>播放位置 {cursor.toFixed(2)} s</span>
              <button
                onClick={() =>
                  change({
                    ...selection,
                    range: [
                      cursor,
                      Math.max(cursor, selection.range?.[1] ?? item.end),
                    ],
                  })
                }
              >
                设为反馈起点
              </button>
              <button
                onClick={() =>
                  change({
                    ...selection,
                    range: [
                      Math.min(cursor, selection.range?.[0] ?? item.start),
                      cursor,
                    ],
                  })
                }
              >
                设为反馈终点
              </button>
            </div>
          )}
          {compare && item.kind === "video" && previous && (
            <p className="muted">
              点击关键帧时，基准有唯一对应画面且可跳转才一起定位。手动拖动进度条互不影响。
            </p>
          )}
          <div className="validation-keyframes" aria-label="事件关键帧">
            {run.evidence
              .filter((e) => e.kind === "image")
              .map((e) => (
                <button
                  key={e.id}
                  title={e.point}
                  onClick={() => {
                    if (item.kind === "video" && video.current) {
                      const other = baselineVideo.current;
                      const baselineTime =
                        compare && active && previous && other
                          ? pairedBaselineKeyframeTime({
                              run,
                              current: item,
                              currentMedia: video.current,
                              keyframe: e,
                              displayedBaseline: previous,
                              baselineMedia: other,
                            })
                          : undefined;
                      video.current.currentTime = e.start;
                      video.current.pause();
                      setCursor(e.start);
                      if (other && baselineTime !== undefined) {
                        other.pause();
                        other.currentTime = baselineTime;
                      }
                    } else select(e);
                  }}
                >
                  <img
                    loading="lazy"
                    src={assetUrl("validation", `${run.id}/${e.id}`)}
                    alt={e.point}
                  />
                  <span>
                    {e.start.toFixed(2)} s · {e.point}
                  </span>
                </button>
              ))}
          </div>
          <EvidenceStateDetails state={item.state} />
        </>
      )}
    </section>
  );
}
