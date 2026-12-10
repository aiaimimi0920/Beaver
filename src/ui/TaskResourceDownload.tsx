import { useLayoutEffect, useRef, useState } from "react";
import { decodeBase64Bytes } from "../shared/base64-bytes";
import { call, type Run } from "./api";

const limit = 512_000;
const tooLargeError = "文件超过 500 KB，请在工作副本中查看";

export function isTaskResourceDownloadLimit(reason: unknown) {
  return (reason instanceof Error ? reason.message : reason) === tooLargeError;
}

export function taskResourceDownloadBytes(value: unknown, path: string) {
  const data = value as Partial<{
    path: string;
    bytes: number;
    base64: string;
  }> | null;
  const mismatch = "下载数据与所选文件不一致。";
  if (
    data?.path !== path ||
    typeof data.bytes !== "number" ||
    !Number.isSafeInteger(data.bytes) ||
    data.bytes < 0 ||
    data.bytes > limit ||
    typeof data.base64 !== "string" ||
    data.base64.length !== 4 * Math.ceil(data.bytes / 3)
  )
    throw new Error(mismatch);
  const bytes = decodeBase64Bytes(data.base64);
  if (bytes.length !== data.bytes) throw new Error(mismatch);
  return bytes;
}

export function TaskResourceDownload({
  taskId,
  path,
  enabled,
  run,
}: {
  taskId: string;
  path: string;
  enabled: boolean;
  run: Run;
}) {
  const [overLimit, setOverLimit] = useState(false);
  const active = useRef<object | null>(null);
  useLayoutEffect(() => {
    active.current = {};
    return () => {
      active.current = null;
    };
  }, []);
  const download = () => {
    if (!enabled || overLimit || !active.current) return;
    const intent = active.current;
    void run(async () => {
      let data: unknown;
      try {
        data = await call("task.resourceBytes", { id: taskId, path });
      } catch (reason) {
        if (active.current !== intent) return;
        if (!isTaskResourceDownloadLimit(reason)) throw reason;
        setOverLimit(true);
        return;
      }
      if (active.current !== intent) return;
      const bytes = taskResourceDownloadBytes(data, path);
      const href = URL.createObjectURL(
        new Blob([bytes], { type: "application/octet-stream" }),
      );
      const link = document.createElement("a");
      link.href = href;
      link.download = path.split(/[\\/]/).at(-1) || "resource";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(href), 1000);
    });
  };
  return (
    <>
      <button
        type="button"
        disabled={!enabled}
        aria-disabled={overLimit || undefined}
        onClick={download}
      >
        下载原始文件（限 500 KiB）
      </button>
      <span role="status">{overLimit && "此文件超过 500 KiB"}</span>
      {overLimit && (
        <button
          type="button"
          disabled={!enabled}
          onClick={() => void run(() => call("task.reveal", { id: taskId }))}
        >
          打开工作副本
        </button>
      )}
    </>
  );
}
