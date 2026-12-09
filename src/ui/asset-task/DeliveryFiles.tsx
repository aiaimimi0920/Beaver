import { useEffect, useLayoutEffect, useState } from "react";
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
  | { kind: "image"; mime: string }
  | { kind: "text" | "legacy" }
  | { kind: "export-only"; extension: string };

function previewFormat(path: string): PreviewFormat {
  const extension = path.split(".").pop()?.toLowerCase() || "";
  const mime = rasterTypes.get(extension);
  if (mime) return { kind: "image", mime };
  if (textExtensions.has(extension)) return { kind: "text" };
  // Only bypass the read for a known suffix with a filename stem.
  if (
    !path.includes("\\") &&
    path.lastIndexOf(".") > path.lastIndexOf("/") + 1 &&
    exportOnlyExtensions.has(extension)
  )
    return { kind: "export-only", extension };
  return { kind: "legacy" };
}

type Props = {
  candidate: DeliveryCandidate;
  run: Run;
};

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
  const [preview, setPreview] = useState<{
    path: string;
    url?: string;
    text?: string;
  } | null>(null);
  const [exported, setExported] = useState("");
  const [reads] = useState(() => new DeliveryFileReads());
  const [pendingPaths, setPendingPaths] = useState<string[]>([]);
  useLayoutEffect(() => {
    reads.open();
    return () => reads.close();
  }, [reads]);
  useEffect(
    () => () => {
      if (preview?.url) URL.revokeObjectURL(preview.url);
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
  const view = (path: string, format: PreviewFormat) => {
    const current = reads.preview();
    if (format.kind === "export-only") {
      const open =
        format.extension === "blend"
          ? "请用 Blender 打开。"
          : "请使用相应软件打开。";
      setPreview({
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
      format.kind === "text" &&
      "__TAURI__" in window &&
      !path.includes("\\") &&
      path.lastIndexOf(".") > path.lastIndexOf("/") + 1;
    return run(async () => {
      const file = await readFile(
        path,
        current,
        nativeTextPrefix ? "verifiedTextPrefix" : "full",
      );
      if (!file || !current()) return;
      if (format.kind === "text") {
        setPreview({
          path,
          text: nativeTextPrefix
            ? deliveryVerifiedTextPrefix(file)
            : deliveryTextPreview(deliveryFullBase64(file)),
        });
        return;
      }
      const bytes = Uint8Array.from(atob(deliveryFullBase64(file)), (c) =>
        c.charCodeAt(0),
      );
      if (format.kind === "image") {
        setPreview({
          path,
          url: URL.createObjectURL(new Blob([bytes], { type: format.mime })),
        });
      } else {
        setPreview({
          path,
          text: "此格式请下载或导出后查看；.blend 文件需使用 Blender 打开。",
        });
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
        const bytes = Uint8Array.from(atob(deliveryFullBase64(file)), (c) =>
          c.charCodeAt(0),
        );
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
                <button onClick={() => void view(path, format)}>
                  {format.kind === "export-only" ? "查看方式" : "查看"}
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
      {preview && (
        <figure>
          <figcaption>
            {preview.path} · 候选 {candidate.id}
          </figcaption>
          {preview.url ? (
            <img src={preview.url} alt={`已提交文件 ${preview.path}`} />
          ) : (
            <pre>{preview.text}</pre>
          )}
        </figure>
      )}
    </section>
  );
}
