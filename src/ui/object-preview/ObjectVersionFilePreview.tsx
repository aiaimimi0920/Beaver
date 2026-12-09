import {
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { call } from "../api";
import { FrozenMedia } from "../FrozenMedia";
import { ObjectScenePreview } from "./ObjectScenePreview";
import { scenePreviewLabel } from "./object-scene-preview";
import {
  readFrozenObjectVersion,
  type ObjectCatalogRecord,
  type ObjectCatalogVersion,
} from "../../shared/object-catalog";
import {
  ObjectVersionFile,
  type VersionFileRequest,
  type VersionFileResponse,
} from "./object-version-file";

type PreviewMode = "file" | "scene";
type FileSelection = { mode: PreviewMode; target: VersionFileRequest };
type VersionScope = Pick<
  VersionFileRequest,
  "projectId" | "objectId" | "versionId"
>;
type FrozenFiles = NonNullable<
  ReturnType<typeof readFrozenObjectVersion>
>["files"];

function sameMember(left: VersionFileRequest, right: VersionFileRequest) {
  return (
    left.path === right.path &&
    left.sha256 === right.sha256 &&
    left.versionId === right.versionId &&
    left.objectId === right.objectId &&
    left.projectId === right.projectId
  );
}

export function ObjectVersionFilePreview({
  object,
  version,
}: {
  object: ObjectCatalogRecord;
  version: ObjectCatalogVersion;
}) {
  const [session] = useState(() => new ObjectVersionFile(call));
  const [selection, setSelection] = useState<FileSelection | null>(null);
  const opener = useRef<HTMLButtonElement>(null);
  useEffect(() => () => session.cancel(), [session]);
  const manifest = readFrozenObjectVersion(object, version);
  if (!manifest) return <p role="alert">版本清单无效，无法预览。</p>;
  const close = () => {
    session.cancel();
    setSelection(null);
    opener.current?.focus();
    opener.current = null;
  };
  const open = (
    mode: PreviewMode,
    target: VersionFileRequest,
    button: HTMLButtonElement,
  ) => {
    opener.current = button;
    if (selection?.mode === mode && sameMember(selection.target, target)) {
      close();
      return;
    }
    setSelection({ mode, target });
    if (mode === "file") void session.open(target);
    else session.cancel();
  };
  return (
    <section aria-label="版本文件预览">
      <p>冻结版本：{version.versionId}；从版本存储读取，不读取当前项目文件。</p>
      {manifest.files.length ? (
        <VersionFileRows
          scope={manifest}
          files={manifest.files}
          selection={selection}
          session={session}
          open={open}
          close={close}
        />
      ) : (
        <p>该版本没有文件。</p>
      )}
    </section>
  );
}

export function VersionFileRows({
  scope,
  files,
  selection,
  session,
  open,
  close,
}: {
  scope: VersionScope;
  files: FrozenFiles;
  selection: FileSelection | null;
  session: ObjectVersionFile;
  open: (
    mode: PreviewMode,
    target: VersionFileRequest,
    button: HTMLButtonElement,
  ) => void;
  close: () => void;
}) {
  const pane = useId();
  return (
    <ul>
      {files.map((file) => {
        const preview = scenePreviewLabel(file.path);
        const target = {
          projectId: scope.projectId,
          objectId: scope.objectId,
          versionId: scope.versionId,
          path: file.path,
          sha256: file.sha256,
        };
        const mode =
          selection && sameMember(selection.target, target)
            ? selection.mode
            : null;
        const body = mode === "file";
        const scene = mode === "scene" && !!preview;
        return (
          <li key={file.path}>
            <button
              type="button"
              aria-expanded={body}
              aria-controls={body ? pane : undefined}
              onClick={(event) => open("file", target, event.currentTarget)}
            >
              {file.path}
            </button>{" "}
            <small>
              {file.role} · {file.bytes} 字节
            </small>
            {preview && (
              <button
                type="button"
                aria-expanded={scene}
                aria-controls={scene ? pane : undefined}
                onClick={(event) => open("scene", target, event.currentTarget)}
              >
                {preview}
              </button>
            )}
            {body && (
              <div id={pane}>
                <VersionFileView
                  session={session}
                  expected={target}
                  close={close}
                />
              </div>
            )}
            {scene && (
              <div id={pane}>
                <button type="button" onClick={close}>
                  关闭预览
                </button>
                <ObjectScenePreview target={target} />
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function VersionFileView({
  session,
  expected,
  close = session.cancel,
}: {
  session: ObjectVersionFile;
  expected?: VersionFileRequest;
  close?: () => void;
}) {
  const state = useSyncExternalStore(
    session.subscribe,
    session.getSnapshot,
    session.getSnapshot,
  );
  if (!state.request || (expected && !sameMember(state.request, expected)))
    return null;
  return (
    <section aria-label="冻结版本文件内容">
      <h4>{state.request.path}</h4>
      <p style={{ overflowWrap: "anywhere" }}>
        {state.request.versionId} · SHA-256：{state.request.sha256}
      </p>
      <button type="button" onClick={close}>
        关闭预览
      </button>
      {state.loading && <p role="status">正在校验并读取版本文件…</p>}
      {state.error && <p role="alert">无法预览：{state.error}</p>}
      {state.response && (
        <VersionFileContent
          key={JSON.stringify(state.request)}
          response={state.response}
        />
      )}
    </section>
  );
}

function VersionFileContent({ response }: { response: VersionFileResponse }) {
  const { content } = response;
  if (content.kind === "tooLarge")
    return <p>超过 8 MiB 预览上限；本次未校验内容摘要。</p>;
  if (content.kind === "unsupported")
    return (
      <p>
        内容摘要已校验；当前文件格式不支持内联预览。Godot 场景、Blender 和
        GLB/glTF 文件可使用上方预览入口。
      </p>
    );
  if (content.kind === "text")
    return (
      <>
        <p>内容摘要已校验；仅显示文本，不执行脚本或渲染场景。</p>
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
      </>
    );
  return <FrozenMedia content={content} name={response.request.path} />;
}
