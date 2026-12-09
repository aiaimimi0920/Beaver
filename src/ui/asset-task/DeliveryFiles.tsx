import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { decodeBase64Bytes } from "../../shared/base64-bytes";
import type { DeliveryCandidate } from "../../shared/asset-delivery";
import { call, type Run } from "../api";
import {
  deliveryDownloadLimit,
  DeliveryFileReads,
} from "./delivery-file-reads";
import {
  deliveryFullBase64,
  deliveryTextPreview,
  deliveryVerifiedTextPrefix,
} from "./delivery-text-preview";

const rasterTypes = new Map([
  ["png", "image/png"],
  ["jpg", "image/jpeg"],
  ["jpeg", "image/jpeg"],
  ["webp", "image/webp"],
]);
const audioTypes = new Map([
  ["wav", "audio/wav"],
  ["mp3", "audio/mpeg"],
  ["ogg", "audio/ogg"],
  ["m4a", "audio/mp4"],
  ["flac", "audio/flac"],
]);
const textExtensions = new Set(["txt", "md", "json", "csv", "log"]);
const exportOnlyExtensions = new Set([
  "blend",
  "glb",
  "gltf",
  "bin",
  "fbx",
  "obj",
  "stl",
  "svg",
  "zip",
]);

type PreviewFormat =
  | { kind: "image" | "audio"; mime: string }
  | { kind: "text" | "legacy" }
  | { kind: "export-only"; extension: string };

function hasFilenameStem(path: string) {
  return (
    !path.includes("\\") && path.lastIndexOf(".") > path.lastIndexOf("/") + 1
  );
}

function previewFormat(path: string): PreviewFormat {
  const extension = path.split(".").pop()?.toLowerCase() || "";
  const mime = rasterTypes.get(extension);
  if (mime) return { kind: "image", mime };
  if (textExtensions.has(extension)) return { kind: "text" };
  // Only bypass the read for a known suffix with a filename stem.
  if (hasFilenameStem(path)) {
    const audio = audioTypes.get(extension);
    if (audio) return { kind: "audio", mime: audio };
    if (exportOnlyExtensions.has(extension))
      return { kind: "export-only", extension };
  }
  return { kind: "legacy" };
}

type Props = {
  candidate: DeliveryCandidate;
  run: Run;
};

type AudioSelection = { path: string; sha256: string };
type FilePreview =
  | { kind: "image"; path: string; url: string }
  | { kind: "text"; path: string; text: string }
  | (AudioSelection & { kind: "audio"; blob: Blob; readId: number })
  | (AudioSelection & { kind: "audio-pending" | "audio-error" });

function DeliveryAudio({
  path,
  blob,
  player,
  onError,
}: {
  path: string;
  blob: Blob;
  player: RefObject<HTMLAudioElement | null>;
  onError: () => void;
}) {
  useLayoutEffect(() => {
    const audio = player.current;
    if (!audio) return;
    // The mounted player owns this URL, even if a later read wins before paint.
    const url = URL.createObjectURL(blob);
    audio.src = url;
    return () => {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      URL.revokeObjectURL(url);
    };
  }, [blob, player]);
  return (
    <audio
      ref={player}
      aria-label={`已提交音频 ${path}`}
      controls
      preload="metadata"
      style={{ maxWidth: "100%" }}
      onError={onError}
    />
  );
}

export function DeliveryFiles({ candidate, run }: Props) {
  return (
    <CandidateFiles
      key={JSON.stringify([candidate.taskId, candidate.id])}
      candidate={candidate}
      run={run}
    />
  );
}

function CandidateFiles({ candidate, run }: Props) {
  const [preview, setPreview] = useState<FilePreview | null>(null);
  const audioPlayer = useRef<HTMLAudioElement>(null);
  const audioReadId = useRef(0);
  const [exported, setExported] = useState("");
  const [reads] = useState(() => new DeliveryFileReads());
  const [pendingPaths, setPendingPaths] = useState<string[]>([]);
  const visiblePreview =
    preview &&
    "sha256" in preview &&
    candidate.files[preview.path] !== preview.sha256
      ? null
      : preview;
  useLayoutEffect(() => {
    reads.open();
    return () => reads.close();
  }, [reads]);
  useLayoutEffect(() => {
    if (preview !== visiblePreview) {
      reads.preview();
      setPreview(null);
    }
  }, [preview, reads, visiblePreview]);
  useEffect(
    () => () => {
      if (preview?.kind === "image") URL.revokeObjectURL(preview.url);
    },
    [preview],
  );
  const readFile = async (
    path: string,
    current: () => boolean,
    mode: "full" | "verifiedTextPrefix",
  ) => {
    if (!current()) return;
    try {
      const response = await call<unknown>("assetTask.deliveryFile", {
        id: candidate.taskId,
        candidateId: candidate.id,
        path,
        ...(mode === "verifiedTextPrefix" ? { textPreview: true } : {}),
      });
      if (!current()) return;
      if (
        !response ||
        typeof response !== "object" ||
        !("path" in response) ||
        response.path !== path ||
        !("sha256" in response) ||
        response.sha256 !== candidate.files[path]
      )
        throw new Error(`文件回执与当前候选不一致：${path}`);
      return response;
    } catch (error) {
      if (current()) throw error;
    }
  };
  const view = (path: string, sha256: string, format: PreviewFormat) => {
    const current = reads.preview();
    const selection = format.kind === "audio" ? { path, sha256 } : null;
    audioPlayer.current?.pause();
    if (selection) setPreview({ ...selection, kind: "audio-pending" });
    else setPreview((old) => (old && "sha256" in old ? null : old));
    if (format.kind === "export-only") {
      const open =
        format.extension === "blend"
          ? "请用 Blender 打开。"
          : "请使用相应软件打开。";
      setPreview({
        kind: "text",
        path,
        text:
          "此格式不支持在此预览，" +
          open +
          "可下载单个文件；超过 16 MiB 时请导出全部候选文件。",
      });
      return;
    }
    // Paired native renderer/bridge supports the prefix mode. Legacy or
    // ambiguous filenames keep their original full-read route up front.
    const nativeTextPrefix =
      format.kind === "text" && "__TAURI__" in window && hasFilenameStem(path);
    return run(async () => {
      try {
        const file = await readFile(
          path,
          current,
          nativeTextPrefix ? "verifiedTextPrefix" : "full",
        );
        if (!file || !current()) return;
        if (format.kind === "text") {
          setPreview({
            kind: "text",
            path,
            text: nativeTextPrefix
              ? deliveryVerifiedTextPrefix(file)
              : deliveryTextPreview(deliveryFullBase64(file)),
          });
          return;
        }
        const bytes = decodeBase64Bytes(deliveryFullBase64(file));
        if (format.kind === "audio" && selection) {
          setPreview({
            ...selection,
            kind: "audio",
            blob: new Blob([bytes], { type: format.mime }),
            readId: ++audioReadId.current,
          });
        } else if (format.kind === "image") {
          setPreview({
            kind: "image",
            path,
            url: URL.createObjectURL(new Blob([bytes], { type: format.mime })),
          });
        } else {
          setPreview({
            kind: "text",
            path,
            text: "此格式请下载或导出后查看；.blend 文件需使用 Blender 打开。",
          });
        }
      } catch (error) {
        if (!current()) return;
        if (selection) setPreview({ ...selection, kind: "audio-error" });
        throw error;
      }
    });
  };
  const download = (path: string) => {
    const ticket = reads.download(path);
    if (!ticket) return;
    setPendingPaths(reads.pendingPaths);
    return run(async () => {
      try {
        const file = await readFile(path, ticket.current, "full");
        if (!file || !ticket.current()) return;
        const bytes = decodeBase64Bytes(deliveryFullBase64(file));
        const url = URL.createObjectURL(
          new Blob([bytes], { type: "application/octet-stream" }),
        );
        const link = document.createElement("a");
        link.href = url;
        link.download = path.split("/").pop() || "candidate";
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      } finally {
        if (ticket.finish()) setPendingPaths(reads.pendingPaths);
      }
    });
  };
  return (
    <section className="delivery-files">
      <p>以下内容来自提交时的文件副本。左侧观察窗口显示实时场景。</p>
      <button
        onClick={() =>
          void run(async () => {
            const result = await call<{ path: string }>(
              "assetTask.deliveryExport",
              { id: candidate.taskId, candidateId: candidate.id },
            );
            if (reads.active) setExported(result.path);
          })
        }
      >
        导出全部候选文件
      </button>
      {exported && (
        <p role="status">
          已导出：<code>{exported}</code>
        </p>
      )}
      {pendingPaths.length > 0 && (
        <p role="status">
          正在读取 {pendingPaths.length} 项下载（最多同时读取{" "}
          {deliveryDownloadLimit} 项）。
        </p>
      )}
      <ul>
        {Object.entries(candidate.files).map(([path, hash]) => {
          const format = previewFormat(path);
          const downloading = pendingPaths.includes(path);
          return (
            <li key={path}>
              <strong>{path}</strong>
              <small>SHA-256：{hash}</small>
              <div className="asset-toolbar">
                <button onClick={() => void view(path, hash, format)}>
                  {format.kind === "export-only"
                    ? "查看方式"
                    : format.kind === "audio"
                      ? "试听"
                      : "查看"}
                </button>
                <button
                  aria-busy={downloading || undefined}
                  aria-disabled={
                    downloading || pendingPaths.length >= deliveryDownloadLimit
                      ? true
                      : undefined
                  }
                  onClick={() => void download(path)}
                >
                  下载
                </button>
              </div>
            </li>
          );
        })}
      </ul>
      {visiblePreview && (
        <figure>
          <figcaption>
            {visiblePreview.path} · 候选 {candidate.id}
          </figcaption>
          {visiblePreview.kind === "image" && (
            <img
              src={visiblePreview.url}
              alt={`已提交文件 ${visiblePreview.path}`}
            />
          )}
          {visiblePreview.kind === "text" && <pre>{visiblePreview.text}</pre>}
          {visiblePreview.kind === "audio-pending" && (
            <p role="status">正在读取候选音频…</p>
          )}
          {visiblePreview.kind === "audio-error" && (
            <p role="alert">此音频无法播放，请下载原文件。</p>
          )}
          {visiblePreview.kind === "audio" && (
            <DeliveryAudio
              key={visiblePreview.readId}
              path={visiblePreview.path}
              blob={visiblePreview.blob}
              player={audioPlayer}
              onError={() =>
                setPreview((old) =>
                  old === visiblePreview
                    ? {
                        kind: "audio-error",
                        path: visiblePreview.path,
                        sha256: visiblePreview.sha256,
                      }
                    : old,
                )
              }
            />
          )}
        </figure>
      )}
    </section>
  );
}
