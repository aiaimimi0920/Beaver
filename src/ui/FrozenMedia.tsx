import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import { decodeBase64Bytes } from "../shared/base64-bytes";
import type { FrozenMediaContent } from "../shared/frozen-media";

const CHECKER =
  "repeating-conic-gradient(#65717d 0% 25%, #8794a1 0% 50%) 0 0 / 16px 16px";

export function frozenPixelInspectionWidth(width: number, height: number) {
  // Pixel assets can be examined without upscaling ordinary reference art.
  return width > 0 && height > 0 && Math.max(width, height) <= 128
    ? width * 4
    : null;
}

export function frozenImagePreviewStyle(enlarged?: number): CSSProperties {
  if (enlarged === undefined)
    return { maxWidth: "100%", maxHeight: "32rem", objectFit: "contain" };
  return {
    width: enlarged,
    maxWidth: "none",
    maxHeight: "none",
    imageRendering: "pixelated",
    display: "block",
  };
}

function FrozenImage({
  url,
  name,
  checkered,
  onError,
}: {
  url: string;
  name: string;
  checkered: boolean;
  onError: () => void;
}) {
  const [inspection, setInspection] = useState<{
    width: number;
    height: number;
    enlarged: number;
  }>();
  const [zoom, setZoom] = useState(false);
  const viewport = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    // A new inspection starts at the original upper-left pixel.
    if (zoom) viewport.current?.scrollTo(0, 0);
  }, [zoom]);
  return (
    <>
      <div
        ref={viewport}
        role={zoom ? "region" : undefined}
        aria-label={zoom ? "放大的像素预览，可滚动" : undefined}
        tabIndex={zoom ? 0 : undefined}
        style={
          zoom
            ? {
                maxWidth: "100%",
                minWidth: 0,
                maxHeight: "32rem",
                overflow: "auto",
              }
            : { display: "contents" }
        }
      >
        <img
          src={url}
          alt={name}
          style={{
            ...frozenImagePreviewStyle(zoom ? inspection?.enlarged : undefined),
            background: zoom && checkered ? CHECKER : undefined,
          }}
          onLoad={({ currentTarget: image }) => {
            const { naturalWidth: width, naturalHeight: height } = image;
            const enlarged = frozenPixelInspectionWidth(width, height);
            if (enlarged !== null) setInspection({ width, height, enlarged });
          }}
          onError={onError}
        />
      </div>
      {inspection && (
        <div>
          <small>
            {inspection.width} × {inspection.height} px
          </small>{" "}
          <button
            type="button"
            aria-pressed={zoom}
            title="只放大预览，不修改原图"
            onClick={() => setZoom((value) => !value)}
          >
            放大像素
          </button>
        </div>
      )}
    </>
  );
}

export function FrozenMedia({
  content,
  name,
  visible,
}: {
  content: FrozenMediaContent;
  name: string;
  visible?: boolean;
}) {
  const audio = useRef<HTMLAudioElement>(null);
  const [url, setUrl] = useState("");
  const [error, setError] = useState(false);
  useEffect(() => {
    const bytes = decodeBase64Bytes(content.base64);
    const source = URL.createObjectURL(
      new Blob([bytes], { type: content.mime }),
    );
    setUrl(source);
    setError(false);
    return () => URL.revokeObjectURL(source);
  }, [content]);
  // A visited checkpoint stays mounted even after its disclosure closes.
  useLayoutEffect(() => {
    const player = audio.current;
    if (!player || visible === undefined) return;
    const pause = () => {
      if (!player.paused) player.pause();
    };
    if (!visible) pause();
    return pause;
  }, [content.kind, error, url, visible]);
  return (
    <>
      <p>内容摘要已校验。</p>
      {error ? (
        <p role="alert">媒体解码失败或此设备不支持该格式。</p>
      ) : (
        url &&
        (content.kind === "image" ? (
          <FrozenImage
            key={url}
            url={url}
            name={name}
            checkered={content.mime !== "image/jpeg"}
            onError={() => setError(true)}
          />
        ) : (
          <audio
            ref={audio}
            src={url}
            aria-label={name}
            controls
            preload="metadata"
            onPlay={({ currentTarget }) => {
              if (visible === false) currentTarget.pause();
            }}
            onError={() => setError(true)}
          />
        ))
      )}
    </>
  );
}
