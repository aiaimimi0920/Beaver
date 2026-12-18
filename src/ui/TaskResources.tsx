import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import type { Task } from "../shared/types";
import { assetUrl, call, type Run } from "./api";
import { PagedText } from "./PagedText";
import { TaskResourceDownload } from "./TaskResourceDownload";
import { PagedEditor } from "./PagedEditor";
import { TaskResourceModel } from "./TaskResourceModel";
import { TaskResourceAudio } from "./TaskResourceAudio";
import { MusicPreview } from "./music/MusicPreview";
import { listedObjMtl } from "./model-preview-obj";
import { saveExactDocument } from "./document-save-receipt";
import {
  getResourceDraft,
  newResourceDraft,
  readResourceDocument,
  settleResourceDraft,
  storeResourceDraft,
  type ResourceDraft,
} from "./task-resource-document-draft";

type Resource = { path: string; origin: string; exists: boolean };

type ResourceCatalog = {
  taskId: string;
  projectId: string;
  revision: number;
  items: Resource[];
};

type TaskResourcesProps = {
  task: Task;
  paneVisible?: boolean;
  run: Run;
  feedback: (path: string) => void;
};

type TaskResourceSelection = {
  projectId: string;
  taskId: string;
  revision: number;
  path: string;
};

const videoPath = (path: string) => /\.webm$/i.test(path);

export function taskResourceVideoPath(
  scope: TaskResourceSelection,
  catalog: ResourceCatalog | undefined,
  visible: boolean,
) {
  if (
    !visible ||
    !videoPath(scope.path) ||
    !catalog ||
    scope.projectId !== catalog.projectId ||
    scope.taskId !== catalog.taskId ||
    scope.revision !== catalog.revision ||
    !catalog.items.some((item) => item.path === scope.path && item.exists)
  )
    return;
  return scope.path;
}

export function TaskResources(props: TaskResourcesProps) {
  return (
    <ScopedTaskResources
      key={JSON.stringify([props.task.projectId, props.task.id])}
      {...props}
    />
  );
}

function ScopedTaskResources({
  task,
  run,
  feedback,
  paneVisible = true,
}: TaskResourcesProps) {
  const [catalog, setCatalog] = useState<ResourceCatalog>();
  const items = catalog?.items ?? [];
  const [selected, setSelected] = useState("");
  const [revision, refresh] = useState(0);
  const [textResult, setTextResult] = useState<
    { key: string; content: string } | { key: string; error: string }
  >();
  const textRead = useRef<{ key: string } | undefined>(undefined);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<ResourceDraft>();
  const [busy, setBusy] = useState(false);
  const scope = { taskId: task.id, projectId: task.projectId, path: selected };
  const active = useRef<object | null>(null);
  const pane = useRef<HTMLElement>(null);
  const [draftError, setDraftError] = useState("");
  useLayoutEffect(() => {
    active.current = {};
    return () => {
      active.current = null;
    };
  }, [task.id, task.projectId]);
  function persist(draft: ResourceDraft) {
    try {
      storeResourceDraft(localStorage, scope, draft);
      setDraftError("");
    } catch {
      setDraftError("草稿缓存失败，请保存或复制后离开。");
    }
  }

  useEffect(() => {
    let live = true;
    setError("");
    void call<Resource[]>("task.resources", { id: task.id })
      .then((value) => {
        if (!live) return;
        setCatalog({
          taskId: task.id,
          projectId: task.projectId,
          revision,
          items: value,
        });
        setSelected((old) =>
          value.some((item) => item.path === old)
            ? old
            : (value[0]?.path ?? ""),
        );
      })
      .catch((e: unknown) => {
        if (live) setError(String(e));
      });
    return () => {
      live = false;
    };
  }, [task.id, task.projectId, revision]);
  const readObjMtl = useCallback(
    async (libraries: unknown) => {
      // The existing preview may still display while another catalogue loads.
      // That catalogue must never authorize a material read in a different scope.
      if (
        catalog?.taskId !== task.id ||
        catalog.projectId !== task.projectId ||
        catalog.revision !== revision ||
        !catalog.items.some((item) => item.exists && item.path === selected)
      )
        return;
      const path = listedObjMtl(
        selected,
        libraries,
        catalog.items.filter((item) => item.exists).map((item) => item.path),
      );
      if (path) return call<string>("task.resourceText", { id: task.id, path });
    },
    [catalog, revision, selected, task.id, task.projectId],
  );
  const currentCatalog = catalog?.revision === revision;
  const item = items.find((entry) => entry.path === selected);
  const image = /\.(png|jpe?g|webp|gif|bmp|svg)$/i.test(selected);
  const video = videoPath(selected);
  const currentVideo = video
    ? taskResourceVideoPath({ ...scope, revision }, catalog, paneVisible)
    : undefined;
  const audio = /\.(wav|ogg|mp3|flac|m4a)$/i.test(selected);
  const score = !!window.beaver.music && selected.endsWith(".bmus");
  const readable =
    score ||
    /\.(md|txt|log|json|gd|tscn|tres|cfg|godot|csv|po|pot)$/i.test(selected);
  const url = assetUrl(`task-${task.id}`, selected, String(revision));
  const textKey =
    currentCatalog && readable && item?.exists
      ? JSON.stringify([task.projectId, task.id, revision, selected])
      : "";
  const currentText =
    textKey && textResult?.key === textKey ? textResult : undefined;
  // A later selection may reuse the same path; only its new read can settle.
  useLayoutEffect(() => {
    textRead.current = undefined;
    setTextResult(undefined);
    return () => {
      textRead.current = undefined;
    };
  }, [textKey]);
  useEffect(() => {
    setError("");
  }, [task.id, selected, revision, item?.exists, readable]);
  useEffect(() => {
    if (!paneVisible || !textKey || textRead.current?.key === textKey) return;
    const request = { key: textKey };
    textRead.current = request;
    void call<unknown>("task.resourceText", { id: task.id, path: selected })
      .then((value) => {
        if (typeof value !== "string") throw new Error("文件内容响应不符");
        if (textRead.current === request)
          setTextResult({ key: textKey, content: value });
      })
      .catch((reason: unknown) => {
        if (textRead.current === request)
          setTextResult({
            key: textKey,
            error: String(reason) || "文件读取失败",
          });
      });
  }, [paneVisible, selected, task.id, textKey]);

  return (
    <section ref={pane} className="task-resources">
      <header>
        <select
          aria-label="任务相关文件"
          value={selected}
          disabled={!!editing || busy}
          onChange={(e) => setSelected(e.target.value)}
        >
          {!items.length && <option value="">暂无参考或修改文件</option>}
          {items.map((entry) => (
            <option key={entry.path} value={entry.path}>
              {entry.origin} · {entry.path}
              {entry.exists ? "" : "（已删除 / 不存在）"}
            </option>
          ))}
        </select>
        <button
          disabled={!!editing || busy}
          onClick={() => refresh((old) => old + 1)}
        >
          刷新
        </button>
        <TaskResourceDownload
          key={JSON.stringify([task.projectId, task.id, revision, selected])}
          taskId={task.id}
          path={selected}
          enabled={paneVisible && currentCatalog && !!item?.exists && !busy}
          run={run}
        />
      </header>
      <div className="resource-preview">
        {editing ? (
          <div className="resource-editor">
            <small>编辑项目当前版本 · 不覆盖执行副本</small>
            {draftError && <p role="alert">{draftError}</p>}
            <PagedEditor
              label="修正相关文档"
              value={editing.text}
              disabled={busy}
              change={(value) => {
                const next = newResourceDraft(task.projectId, {
                  path: editing.path,
                  text: value,
                  revision: editing.revision,
                });
                persist(next);
                setEditing(next);
              }}
            />
            <footer>
              <button
                disabled={busy}
                onClick={() => {
                  const intent = active.current;
                  setBusy(true);
                  void settleResourceDraft(localStorage, scope, editing)
                    .then(() => {
                      if (active.current === intent) setEditing(undefined);
                    })
                    .catch(() => {
                      if (active.current === intent)
                        setDraftError("无法更新本地草稿，原文仍保留。");
                    })
                    .finally(() => {
                      if (active.current === intent) setBusy(false);
                    });
                }}
              >
                取消
              </button>
              <button
                className="primary"
                disabled={busy}
                onClick={() => {
                  const intent = active.current;
                  setBusy(true);
                  void run(async () => {
                    await saveExactDocument(
                      {
                        id: task.projectId,
                        path: editing.path,
                        text: editing.text,
                        revision: editing.revision,
                      },
                      (input) => call("document.save", input),
                      "__TAURI__" in window,
                    );
                    try {
                      await settleResourceDraft(localStorage, scope, editing);
                    } catch {
                      if (active.current === intent)
                        setDraftError(
                          "项目文档已保存，但本地草稿缓存未能更新；原文仍保留。",
                        );
                      return;
                    }
                    if (active.current !== intent) return;
                    setEditing(undefined);
                    if (!pane.current?.getClientRects().length) return;
                    feedback(
                      editing.path +
                        "（已人工修正项目版本，请检查差异并保留修正）",
                    );
                  }).finally(() => {
                    if (active.current === intent) setBusy(false);
                  });
                }}
              >
                保存修正
              </button>
            </footer>
          </div>
        ) : error ? (
          <PagedText text={error} label="文件读取错误" />
        ) : !item ? (
          <PagedText text="暂无相关文件" label="任务资源" />
        ) : !item.exists ? (
          <PagedText text="此文件不在任务副本中。" label="文件状态" />
        ) : image ? (
          <img
            src={url}
            alt={selected}
            onError={() => setError("图片预览失败，请刷新或打开工作副本。")}
          />
        ) : video ? (
          currentVideo ? (
            <TaskResourceVideo key={url} url={url} name={currentVideo} />
          ) : null
        ) : audio ? (
          <TaskResourceAudio
            key={url}
            url={url}
            name={selected}
            visible={paneVisible}
            onError={() => setError("音频预览失败，请刷新或打开工作副本。")}
          />
        ) : /\.(glb|gltf|obj)$/i.test(selected) ? (
          <TaskResourceModel
            key={url}
            visible={paneVisible && currentCatalog}
            url={url}
            fit
            readObjMtl={readObjMtl}
          />
        ) : readable && currentText && "error" in currentText ? (
          <div role="alert">
            <PagedText text={currentText.error} label="文件读取错误" />
          </div>
        ) : readable && !currentText ? (
          <p role="status">
            {currentCatalog ? "等待读取当前文件…" : "等待当前文件清单…"}
          </p>
        ) : score && currentText && "content" in currentText ? (
          paneVisible && (
            <MusicPreview key={textKey} text={currentText.content} />
          )
        ) : (
          <PagedText
            key={selected}
            text={
              currentText && "content" in currentText
                ? currentText.content
                : "此格式请在工作副本中用对应工具查看。"
            }
            label="任务文件内容"
          />
        )}
      </div>
      <footer>
        <small>任务副本 · {items.length} 个相关文件</small>
        <button
          disabled={!selected || !!editing || busy}
          onClick={() => feedback(selected)}
        >
          针对文件反馈
        </button>
        {selected.endsWith(".md") && (
          <button
            disabled={!!editing || busy || !currentCatalog}
            onClick={() => {
              const intent = active.current;
              setDraftError("");
              setBusy(true);
              void run(async () => {
                const cached = await getResourceDraft(localStorage, scope);
                if (cached) {
                  if (active.current === intent) setEditing(cached);
                  return;
                }
                const raw = await call("document.read", {
                  id: task.projectId,
                  path: selected,
                });
                if (active.current === intent)
                  setEditing(
                    newResourceDraft(
                      task.projectId,
                      readResourceDocument(selected, raw),
                    ),
                  );
              }).finally(() => {
                if (active.current === intent) setBusy(false);
              });
            }}
          >
            编辑项目文档
          </button>
        )}
      </footer>
    </section>
  );
}

export function taskResourceVideoStreamUrl(
  url: string,
  native: boolean,
): string {
  if (!native) return url;
  const canonical =
    /^(http:\/\/beaver-asset\.localhost\/task-[^/?#]+\/[^?#]+)(?:\?v=(\d+))?$/.exec(
      url,
    );
  if (!canonical || !videoPath(canonical[1]!)) return url;
  return (
    url + (canonical[2] === undefined ? "?" : "&") + "stream=bounded-webm-v1"
  );
}

export function TaskResourceVideo({
  url,
  name,
}: {
  url: string;
  name: string;
}) {
  const media = useRef<HTMLVideoElement>(null);
  const [opened, setOpened] = useState(false);
  const [failed, setFailed] = useState(false);
  useLayoutEffect(() => {
    const video = media.current;
    const onVisibility = () => {
      if (!document.hidden || !video) return;
      clearTaskResourceVideo(video);
      setOpened(false);
      setFailed(false);
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      if (video) clearTaskResourceVideo(video);
    };
  }, []);
  const playbackUrl = () =>
    taskResourceVideoStreamUrl(url, "__TAURI__" in window);
  const fail = (video: HTMLVideoElement) => {
    if (media.current !== video || video.getAttribute("src") !== playbackUrl())
      return;
    clearTaskResourceVideo(video);
    setFailed(true);
  };
  return (
    <div style={{ height: "100%", minHeight: 0 }}>
      {(!opened || failed) && (
        <button
          type="button"
          onClick={() => {
            const video = media.current;
            if (!video || document.hidden) return;
            setOpened(true);
            setFailed(false);
            video.src = playbackUrl();
            void video.play().catch(() => fail(video));
          }}
        >
          {failed ? "重试播放视频预览" : "播放视频预览"}
        </button>
      )}
      <video
        ref={media}
        controls
        hidden={!opened || failed}
        preload="none"
        aria-label={`任务副本视频：${name}`}
        style={{ width: "100%", maxHeight: "100%", objectFit: "contain" }}
        onLoadedMetadata={(event) => {
          const video = event.currentTarget;
          if (!video.videoWidth || !video.videoHeight) fail(video);
        }}
        onError={(event) => fail(event.currentTarget)}
      />
      {failed && (
        <p role="alert">
          此视频无法解码，或设备不支持该编码。可打开工作副本查看。
        </p>
      )}
    </div>
  );
}

function clearTaskResourceVideo(video: HTMLVideoElement) {
  video.pause();
  if (!video.hasAttribute("src")) return;
  video.removeAttribute("src");
  video.load();
}
