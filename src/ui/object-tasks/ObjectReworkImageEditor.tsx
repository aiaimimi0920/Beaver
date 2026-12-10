import {
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import {
  objectReworkImageSchema,
  type ImageRegion,
  type ObjectReworkImage,
} from "../../shared/object-rework-image";
import type { ObjectCandidateReport } from "../../shared/object-candidate-review";
import { decodeBase64Bytes } from "../../shared/base64-bytes";
import type { ObjectAttemptFile } from "./object-attempt-file";
import type { FeedbackImageDraft } from "./object-candidate-feedback-draft";
import { RegionContextThumbnail } from "../object-preview/RegionContextThumbnail";
import {
  imagePointer,
  paintDraftRegion,
  PreviewRegionGesture,
} from "../object-preview/preview-region-gesture";

type Change = (image: ObjectReworkImage | undefined, pending: boolean) => void;
type ImageSource = Pick<FeedbackImageDraft, "path" | "sha256">;

type Props = {
  viewer: ObjectAttemptFile;
  report: ObjectCandidateReport;
  onChange: Change;
  disabled: boolean;
  draft?: FeedbackImageDraft;
  onDraftChange?: (draft: FeedbackImageDraft | undefined) => void;
};

export function currentReworkImageSource(
  files: ObjectCandidateReport["files"],
  selected: ImageSource | undefined,
): ImageSource | undefined {
  if (
    selected &&
    /\.png$/i.test(selected.path) &&
    files.some(
      (file) => file.path === selected.path && file.after === selected.sha256,
    )
  )
    return selected;
}

function readsImage(
  request: ReturnType<ObjectAttemptFile["getSnapshot"]>["request"],
  source: ImageSource,
) {
  return (
    request?.checkpoint === "output" &&
    request.path === source.path &&
    request.sha256 === source.sha256
  );
}

export function ObjectReworkImageEditor(props: Props) {
  return (
    <ReworkImageEditor key={JSON.stringify(props.report.request)} {...props} />
  );
}

function ReworkImageEditor({
  viewer,
  report,
  onChange,
  disabled,
  draft,
  onDraftChange,
}: Props) {
  const [selected, setSelected] = useState<ImageSource | undefined>(() =>
    draft ? { path: draft.path, sha256: draft.sha256 } : undefined,
  );
  const path = selected?.path ?? "";
  const current = currentReworkImageSource(report.files, selected);
  const attached = !!selected;
  const reportChange = useEffectEvent(onChange);
  useLayoutEffect(() => {
    // Follow the current user selection, not the attachment restored at mount.
    // A compatible refresh preserves its identity; a stale member is blocked
    // before paint, with the original local draft left intact.
    reportChange(undefined, attached);
    if (!current) return;
    void viewer.open("output", current.path, current.sha256);
    return viewer.cancel;
  }, [viewer, current, attached]);
  const state = useSyncExternalStore(
    viewer.subscribe,
    viewer.getSnapshot,
    viewer.getSnapshot,
  );
  const files = report.files.filter(
    (file) => file.after && /\.png$/i.test(file.path),
  );
  const read = current && readsImage(state.request, current) ? state : null;
  const content = read?.response?.content;
  const retryRead = () => {
    if (disabled || !current) return;
    const latest = viewer.getSnapshot();
    if (latest.error && !latest.loading && readsImage(latest.request, current))
      void viewer.open("output", current.path, current.sha256);
  };
  return (
    <fieldset disabled={disabled}>
      <legend>冻结 PNG 区域（可选）</legend>
      <select
        aria-label="反馈图片"
        value={path}
        onChange={(event) => {
          const file = files.find((file) => file.path === event.target.value);
          const next = file?.after
            ? { path: file.path, sha256: file.after }
            : undefined;
          setSelected(next);
          onDraftChange?.(next ? { ...next, regions: [] } : undefined);
        }}
      >
        <option value="">仅文字反馈</option>
        {path && !files.some((file) => file.path === path) && (
          <option value={path} disabled>
            {path}（已不在当前候选中，保留原稿）
          </option>
        )}
        {files.map((file) => (
          <option key={file.path} value={file.path}>
            {file.path}
          </option>
        ))}
      </select>
      {path && (
        <p>
          拖动框选区域，最多 8 个。切换图片会清除框选。仅支持 1 MiB 内、最多
          1600 万像素的 PNG。
        </p>
      )}
      {read?.loading && <p role="status">正在读取冻结图片…</p>}
      {read?.error && <p role="alert">{read.error}</p>}
      {(read?.loading || read?.error) && (
        <button
          type="button"
          disabled={disabled || read.loading}
          onClick={retryRead}
        >
          重试读取同一冻结 PNG
        </button>
      )}
      {path && !current && (
        <p role="alert">
          草稿图片与此审阅不一致，请重新选择；已保留原稿，未自动改用新图片。
        </p>
      )}
      {path &&
        content &&
        (content.kind === "image" && content.mime === "image/png" && current ? (
          <RegionCanvas
            key={JSON.stringify(current)}
            path={path}
            sha256={current.sha256}
            base64={content.base64}
            onChange={onChange}
            disabled={disabled}
            initialRegions={
              draft?.path === path && draft.sha256 === current.sha256
                ? draft.regions
                : []
            }
            onDraftChange={onDraftChange}
          />
        ) : (
          <p role="alert">
            此文件无法用于 PNG 框选，请选择其他文件或仅文字反馈。
          </p>
        ))}
    </fieldset>
  );
}

function RegionCanvas({
  path,
  sha256,
  base64,
  onChange,
  disabled,
  initialRegions,
  onDraftChange,
}: {
  path: string;
  sha256: string;
  base64: string;
  onChange: Change;
  disabled: boolean;
  initialRegions: ImageRegion[];
  onDraftChange?: (draft: FeedbackImageDraft | undefined) => void;
}) {
  const [url, setUrl] = useState("");
  const [size, setSize] = useState<{ width: number; height: number }>();
  const [regions, setRegions] = useState<ImageRegion[]>(initialRegions);
  const [error, setError] = useState("");
  const draftRectangle = useRef<SVGRectElement>(null);
  const [gesture] = useState(
    () =>
      new PreviewRegionGesture((region) =>
        paintDraftRegion(draftRectangle.current, region),
      ),
  );
  const scope = JSON.stringify([path, sha256]);
  const writable = !!size && !error && !disabled && regions.length < 8;
  useLayoutEffect(() => {
    if (!writable) return;
    const cancel = () => gesture.cancel();
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && cancel()) {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    const onVisibility = () => {
      if (document.hidden) cancel();
    };
    window.addEventListener("keydown", onEscape, true);
    window.addEventListener("blur", cancel);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("keydown", onEscape, true);
      window.removeEventListener("blur", cancel);
      document.removeEventListener("visibilitychange", onVisibility);
      cancel();
    };
  }, [gesture, scope, writable]);
  useEffect(() => {
    const bytes = decodeBase64Bytes(base64);
    const source = URL.createObjectURL(
      new Blob([bytes], { type: "image/png" }),
    );
    setUrl(source);
    return () => URL.revokeObjectURL(source);
  }, [base64]);
  function update(next: ImageRegion[]) {
    setRegions(next);
    onDraftChange?.({ path, sha256, regions: next });
    const result = objectReworkImageSchema.safeParse({
      path,
      sha256,
      ...size,
      regions: next,
    });
    onChange(result.success ? result.data : undefined, !result.success);
  }
  function point(event: React.PointerEvent<SVGSVGElement>) {
    return imagePointer(
      event.currentTarget.getBoundingClientRect(),
      event.clientX,
      event.clientY,
    );
  }
  return (
    <div>
      {error && <p role="alert">{error}</p>}
      <div
        style={{
          position: "relative",
          display: "inline-block",
          maxWidth: "100%",
        }}
      >
        {url && (
          <img
            src={url}
            alt={`框选 ${path}`}
            draggable={false}
            style={{ display: "block", maxWidth: "100%", maxHeight: "32rem" }}
            onLoad={(event) => {
              const { naturalWidth: width, naturalHeight: height } =
                event.currentTarget;
              if (
                width > 16384 ||
                height > 16384 ||
                width * height > 16_777_216
              ) {
                setError("图片尺寸超过框选上限。");
                setSize(undefined);
                return;
              }
              setSize({ width, height });
              const result = objectReworkImageSchema.safeParse({
                path,
                sha256,
                width,
                height,
                regions,
              });
              onChange(
                result.success ? result.data : undefined,
                !result.success,
              );
            }}
            onError={() => {
              setSize(undefined);
              setError("PNG 解码失败。");
              onChange(undefined, true);
            }}
          />
        )}
        {size && !error && (
          <svg
            aria-label="图片框选区域"
            viewBox="0 0 1000 1000"
            preserveAspectRatio="none"
            style={{
              position: "absolute",
              inset: 0,
              width: "100%",
              height: "100%",
              touchAction: "none",
              cursor: writable ? "crosshair" : "default",
            }}
            onPointerDown={(event) => {
              if (!writable || event.button !== 0 || !event.isPrimary) return;
              const from = point(event);
              if (!from) return;
              const { currentTarget: element, pointerId: pointer } = event;
              if (
                !gesture.begin(pointer, scope, from, false, () => {
                  if (element.hasPointerCapture(pointer))
                    element.releasePointerCapture(pointer);
                })
              )
                return;
              try {
                element.setPointerCapture(pointer);
                event.preventDefault();
              } catch {
                gesture.cancel(pointer, scope);
              }
            }}
            onPointerMove={(event) => {
              if (!writable) return;
              const { currentTarget, pointerId, clientX, clientY } = event;
              gesture.move(pointerId, scope, () =>
                imagePointer(
                  currentTarget.getBoundingClientRect(),
                  clientX,
                  clientY,
                ),
              );
            }}
            onPointerUp={(event) => {
              const region = gesture.finish(
                event.pointerId,
                scope,
                writable ? point(event) : null,
              )?.region;
              if (region) update([...regions, region]);
            }}
            onPointerCancel={(event) => gesture.cancel(event.pointerId, scope)}
            onLostPointerCapture={(event) =>
              gesture.cancel(event.pointerId, scope)
            }
          >
            {regions.map((region, index) => (
              <g key={index}>
                <rect
                  x={region.x * 1000}
                  y={region.y * 1000}
                  width={region.width * 1000}
                  height={region.height * 1000}
                  fill="#ffcc0033"
                  stroke="#ffcc00"
                  strokeWidth="3"
                />
                <text
                  x={region.x * 1000 + 5}
                  y={region.y * 1000 + 30}
                  fontSize="28"
                  fill="#000"
                  stroke="#fff"
                  paintOrder="stroke"
                >
                  {index + 1}
                </text>
              </g>
            ))}
            <rect
              ref={draftRectangle}
              data-region-draft=""
              visibility="hidden"
              aria-hidden="true"
              pointerEvents="none"
              fill="#ffcc0024"
              stroke="#ffcc00"
              strokeWidth="2"
              strokeDasharray="6 4"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
        )}
      </div>
      <ol>
        {regions.map((region, index) => (
          <li key={index}>
            {size && !error && (
              <RegionContextThumbnail
                source={url}
                width={size.width}
                height={size.height}
                region={region}
                number={index + 1}
              />
            )}
            <label>
              区域 {index + 1} 意见（可选）
              <textarea
                maxLength={1000}
                value={region.prompt}
                onChange={(event) =>
                  update(
                    regions.map((item, i) =>
                      i === index
                        ? { ...item, prompt: event.target.value }
                        : item,
                    ),
                  )
                }
              />
            </label>
            <button
              type="button"
              onClick={() => update(regions.filter((_, i) => i !== index))}
            >
              删除区域 {index + 1}
            </button>
          </li>
        ))}
      </ol>
      {!regions.length && (
        <p>拖动预览区域，松手确认，Esc 取消当前框；也可切回仅文字反馈。</p>
      )}
    </div>
  );
}
