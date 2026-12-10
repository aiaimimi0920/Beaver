import { useState, useSyncExternalStore } from "react";
import { ObjectScenePreview } from "../object-preview/ObjectScenePreview";
import {
  scenePreviewKind,
  scenePreviewLabel,
  type SceneTarget,
} from "../object-preview/object-scene-preview";
import { FrozenMedia } from "../FrozenMedia";
import type { ObjectAttemptFile } from "./object-attempt-file";

export function ObjectAttemptFilePreview({
  session,
  onClose = session.cancel,
  visible = true,
  hideStaticModel = false,
}: {
  session: ObjectAttemptFile;
  onClose?: () => void;
  visible?: boolean;
  hideStaticModel?: boolean;
}) {
  const state = useSyncExternalStore(
    session.subscribe,
    session.getSnapshot,
    session.getSnapshot,
  );
  if (!state.request) return null;
  const content = state.response?.content;
  const preview =
    hideStaticModel && scenePreviewKind(state.request.path) === "static-model"
      ? null
      : scenePreviewLabel(state.request.path);
  return (
    <section aria-label="冻结文件正文">
      <h4>
        {state.request.checkpoint === "input" ? "输入" : "输出"}：
        {state.request.path}
      </h4>
      <p style={{ overflowWrap: "anywhere" }}>
        SHA-256：{state.request.sha256}
      </p>
      <button type="button" onClick={onClose}>
        关闭预览
      </button>
      {preview && (
        <AttemptScene
          key={JSON.stringify(state.request)}
          target={state.request}
          label={preview}
          visible={visible}
        />
      )}
      {state.loading && <p role="status">正在读取冻结文件…</p>}
      {state.error && <p role="alert">无法读取冻结文件：{state.error}</p>}
      {state.response && <p>{state.response.byteCount} 字节</p>}
      {(content?.kind === "image" || content?.kind === "audio") && (
        <FrozenMedia
          key={JSON.stringify(state.request)}
          content={content}
          name={state.request.path}
          visible={visible}
        />
      )}
      {content?.kind === "binary" && (
        <p>二进制或非 UTF-8 文本，不支持正文预览。</p>
      )}
      {content?.kind === "tooLarge" && (
        <p>超过 1 MiB 正文预览上限；本次预览未校验文件完整性。</p>
      )}
      {content?.kind === "text" && (
        <pre
          style={{
            whiteSpace: "pre-wrap",
            overflowWrap: "anywhere",
            maxHeight: "32rem",
            overflow: "auto",
          }}
        >
          {content.text}
        </pre>
      )}
    </section>
  );
}

function AttemptScene({
  target,
  label,
  visible,
}: {
  target: SceneTarget;
  label: string;
  visible: boolean;
}) {
  const [open, setOpen] = useState(false);
  return open ? (
    <ObjectScenePreview target={target} visible={visible} />
  ) : (
    <button type="button" onClick={() => setOpen(true)}>
      {label}
    </button>
  );
}
