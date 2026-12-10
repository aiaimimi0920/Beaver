import { useEffect, useId, useRef, useState } from "react";
import { call } from "../api";
import { PreviewFrameRegions } from "./PreviewFrameRegions";
import { type SceneTarget } from "./object-scene-preview";
import {
  parseSavedFrames,
  type SavedPreviewFrame,
} from "./saved-preview-frames";

type Archive =
  | { revision: string; frames: SavedPreviewFrame[]; error?: never }
  | { revision: string; frames?: never; error: string };

export function SavedPreviewFrames({
  target,
  runId,
  snapshotId,
  refresh,
  visible,
}: {
  target: SceneTarget;
  runId: string;
  snapshotId: string;
  refresh: number;
  visible: boolean;
}) {
  const [disclosure, setDisclosure] = useState({ open: false, closedAt: 0 });
  const [retry, setRetry] = useState(0);
  const [archive, setArchive] = useState<Archive>();
  const [selected, setSelected] = useState("");
  // Preserve one read across collapse/reopen; newer saves or explicit retries supersede it.
  const requested = useRef<{ revision: string } | undefined>(undefined);
  const selectedCapture = useRef(0);
  const pane = useId();
  const open = disclosure.open || refresh > disclosure.closedAt;
  const revision = String(refresh) + ":" + retry;
  useEffect(
    () => () => {
      requested.current = undefined;
    },
    [target, runId, snapshotId],
  );
  useEffect(() => {
    if (!visible || !open) return;
    const read = () => {
      if (document.hidden || requested.current?.revision === revision) return;
      const readReceipt = { revision };
      requested.current = readReceipt;
      void call("validation.preview.saved", {
        projectId: target.projectId,
        runId,
      })
        .then((raw) => {
          if (requested.current !== readReceipt) return;
          const frames = parseSavedFrames(raw, target, runId, snapshotId);
          const newCapture = selectedCapture.current !== refresh;
          selectedCapture.current = refresh;
          setArchive({ revision, frames });
          setSelected((previous) =>
            !newCapture && frames.some((item) => item.id === previous)
              ? previous
              : (frames.at(-1)?.id ?? ""),
          );
        })
        .catch((error: unknown) => {
          if (requested.current === readReceipt)
            setArchive({ revision, error: String(error) });
        });
    };
    document.addEventListener("visibilitychange", read);
    read();
    return () => document.removeEventListener("visibilitychange", read);
  }, [target, runId, snapshotId, refresh, revision, visible, open]);

  const result = archive?.revision === revision ? archive : undefined;
  const frames = result?.frames;
  const saved = frames?.find((item) => item.id === selected);
  return (
    <section aria-label="已保存交互帧">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={pane}
        onClick={() => setDisclosure({ open: !open, closedAt: refresh })}
      >
        {open ? "收起已保存交互帧" : "查看已保存交互帧"}
      </button>
      <div id={pane} hidden={!open}>
        {open && (
          <>
            {!result && <p role="status">正在核对已保存交互帧…</p>}
            {result?.error && (
              <p role="alert">无法读取已保存交互帧：{result.error}</p>
            )}
            {(frames || result?.error) && (
              <button
                type="button"
                onClick={() => setRetry((value) => value + 1)}
              >
                {result?.error ? "重试读取已保存帧" : "刷新已保存帧"}
              </button>
            )}
            {frames && <h5>已保存交互帧（{frames.length} / 8）</h5>}
            {!!frames?.length && (
              <select
                aria-label="已保存交互帧"
                value={selected}
                onChange={(event) => setSelected(event.target.value)}
              >
                {frames.map((item, index) => (
                  <option key={item.id} value={item.id}>
                    {index + 1} · {item.savedAt} · {item.frame.width} ×{" "}
                    {item.frame.height}
                  </option>
                ))}
              </select>
            )}
            {saved && (
              <>
                {saved.selection ? (
                  <PreviewFrameRegions
                    key={saved.id}
                    frame={saved.frame}
                    selection={saved.selection}
                  />
                ) : (
                  <img
                    src={saved.frame.dataUrl}
                    alt="已保存交互帧"
                    style={{ maxWidth: "100%" }}
                  />
                )}
                <p style={{ overflowWrap: "anywhere" }}>
                  快照 {saved.snapshotId} · 帧 {saved.frame.sequence} · 视角{" "}
                  {saved.frame.revision}
                  <br />
                  图像 SHA-256 {saved.frame.sha256}
                </p>
                <details>
                  <summary>冻结来源与相机</summary>
                  <pre style={{ whiteSpace: "pre-wrap" }}>
                    {JSON.stringify(
                      {
                        source: saved.source,
                        camera: saved.frame.camera,
                        width: saved.frame.width,
                        height: saved.frame.height,
                      },
                      null,
                      2,
                    )}
                  </pre>
                </details>
              </>
            )}
            <p>
              保存后可关闭会话并回看，不启动
              场景引擎。每次保存新增不可变图像；每次渲染最多 8 帧、合计 16
              MiB。版本编号帧可附加到发布后任务；尝试输出编号帧可在候选反馈中用于本轮返工或后续中修。三维命中能力以原帧记录为准，图片不替代验收。
            </p>
          </>
        )}
      </div>
    </section>
  );
}
