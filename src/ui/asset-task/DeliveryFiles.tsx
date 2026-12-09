import { useEffect, useRef, useState } from "react";
import type { DeliveryCandidate } from "../../shared/asset-delivery";
import { call, type Run } from "../api";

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

export function DeliveryFiles({
  candidate,
  run,
}: {
  candidate: DeliveryCandidate;
  run: Run;
}) {
  const [preview, setPreview] = useState<{
    path: string;
    url?: string;
    text?: string;
  } | null>(null);
  const [exported, setExported] = useState("");
  const active = useRef(true);
  const reading = useRef(0);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      reading.current++;
    };
  }, []);
  useEffect(
    () => () => {
      if (preview?.url) URL.revokeObjectURL(preview.url);
    },
    [preview],
  );
  const read = (path: string, format: PreviewFormat, download: boolean) => {
    const sequence = ++reading.current;
    if (!download && format.kind === "export-only") {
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
    const current = () => active.current && sequence === reading.current;
    return run(async () => {
      let response: { base64: string };
      try {
        response = await call<{ base64: string }>("assetTask.deliveryFile", {
          id: candidate.taskId,
          candidateId: candidate.id,
          path,
        });
      } catch (error) {
        if (!current()) return;
        throw error;
      }
      if (!current()) return;
      const bytes = Uint8Array.from(atob(response.base64), (c) =>
        c.charCodeAt(0),
      );
      if (download) {
        const url = URL.createObjectURL(
          new Blob([bytes], { type: "application/octet-stream" }),
        );
        const link = document.createElement("a");
        link.href = url;
        link.download = path.split("/").pop() || "candidate";
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      } else if (format.kind === "image") {
        setPreview({
          path,
          url: URL.createObjectURL(new Blob([bytes], { type: format.mime })),
        });
      } else if (format.kind === "text") {
        setPreview({
          path,
          text:
            new TextDecoder().decode(bytes.slice(0, 512 * 1024)) +
            (bytes.length > 512 * 1024 ? "\n[预览已截断，请下载完整文件]" : ""),
        });
      } else {
        setPreview({
          path,
          text: "此格式请下载或导出后查看；.blend 文件需使用 Blender 打开。",
        });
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
            if (active.current) setExported(result.path);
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
      <ul>
        {Object.entries(candidate.files).map(([path, hash]) => {
          const format = previewFormat(path);
          return (
            <li key={path}>
              <strong>{path}</strong>
              <small>SHA-256：{hash}</small>
              <div className="asset-toolbar">
                <button onClick={() => void read(path, format, false)}>
                  {format.kind === "export-only" ? "查看方式" : "查看"}
                </button>
                <button onClick={() => void read(path, format, true)}>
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
