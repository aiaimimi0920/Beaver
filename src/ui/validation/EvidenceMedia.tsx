import { useLayoutEffect, useRef, useState } from "react";
import { assetUrl } from "../api";
import { guardEvidencePlayback } from "./evidence-playback";
import type { Evidence, ValidationRun } from "./types";

export type EvidenceReadStatus = "pending" | "ready" | "unavailable";
export type SelectedEvidenceRead = { key: string; status: EvidenceReadStatus };

export function evidenceMediaKey(run: ValidationRun, item?: Evidence) {
  return JSON.stringify([
    run.projectId,
    run.id,
    run.snapshotId,
    item?.id,
    item?.file,
    item?.sha256,
    item?.kind,
    item?.point,
    item?.start,
    item?.end,
  ]);
}

export function isReadableEvidence(
  run: ValidationRun,
  item: Evidence | undefined,
  view: SelectedEvidenceRead | undefined,
) {
  return (
    !!item &&
    view?.status === "ready" &&
    view.key === evidenceMediaKey(run, item)
  );
}

// Revision query keys isolate cached bytes; the native evidence path is unchanged.
export function reviewMediaUrl(runId: string, item: Evidence, attempt = "") {
  const sha = /^[a-f0-9]{64}$/.test(item.sha256) ? item.sha256 : "";
  return assetUrl(
    "validation",
    `${runId}/${item.id}`,
    attempt ? `${sha}-${attempt}` : sha,
  );
}

export function EvidenceMedia({
  runId,
  item,
  active,
  videoRef,
  seek,
  onRead,
}: {
  runId: string;
  item: Evidence;
  active: boolean;
  videoRef?: React.RefObject<HTMLVideoElement | null>;
  seek?: (time: number) => void;
  onRead?: (status: EvidenceReadStatus) => void;
}) {
  const [read, setRead] = useState({
    attempt: "",
    status: "pending" as EvidenceReadStatus,
  });
  const url = reviewMediaUrl(runId, item, read.attempt);
  const publish = (status: EvidenceReadStatus) =>
    setRead((current) =>
      current.attempt === read.attempt && current.status !== status
        ? { ...current, status }
        : current,
    );
  useLayoutEffect(() => {
    onRead?.(read.status);
  }, [onRead, read.status]);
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
          onLoadedData={(event) => {
            const video = event.currentTarget;
            if (source.current === video)
              publish(
                video.videoWidth > 0 && video.videoHeight > 0
                  ? "ready"
                  : "unavailable",
              );
          }}
          onTimeUpdate={(e) => {
            const video = e.currentTarget;
            if (
              active &&
              !video.ownerDocument.hidden &&
              source.current === video
            )
              seek?.(video.currentTime);
          }}
          onError={() => publish("unavailable")}
        />
      ) : (
        <img
          key={url}
          src={url}
          alt={`采集点 ${item.point}`}
          title="棋盘格表示透明区域，仅用于预览，不改变原图。"
          draggable={false}
          onLoad={(event) =>
            publish(
              event.currentTarget.naturalWidth > 0 &&
                event.currentTarget.naturalHeight > 0
                ? "ready"
                : "unavailable",
            )
          }
          onError={() => publish("unavailable")}
        />
      )}
      {read.status === "unavailable" && (
        <div>
          <p className="validation-error" role="alert">
            媒体无法读取。可以重读同一份已保存的证据，不会重新运行测试。
          </p>
          <button
            type="button"
            aria-label={`重读此证据：${item.point}`}
            disabled={!active}
            onClick={() => {
              const attempt = crypto.randomUUID();
              setRead((old) =>
                old.status === "unavailable"
                  ? { attempt, status: "pending" }
                  : old,
              );
            }}
          >
            重读此证据
          </button>
        </div>
      )}
    </>
  );
}
