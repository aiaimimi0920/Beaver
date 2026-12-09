import { useEffect, useState } from "react";
import type { FrozenMediaContent } from "../shared/frozen-media";

export function decodeFrozenMediaBytes(base64: string) {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index++) {
    bytes[index] = binary.charCodeAt(index);
  }
  return bytes;
}

const CHECKER =
  "repeating-conic-gradient(#65717d 0% 25%, #8794a1 0% 50%) 0 0 / 16px 16px";

export function frozenPixelInspectionWidth(width: number, height: number) {
  // Pixel assets can be examined without upscaling ordinary reference art.
  return width > 0 && height > 0 && Math.max(width, height) <= 128
    ? width * 4
    : null;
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
  return (
    <>
      <img
        src={url}
        alt={name}
        style={{
          maxWidth: "100%",
          maxHeight: "32rem",
          objectFit: "contain",
          background: zoom && checkered ? CHECKER : undefined,
          width: zoom ? inspection?.enlarged : undefined,
          imageRendering: zoom ? "pixelated" : undefined,
        }}
        onLoad={({ currentTarget: image }) => {
          const { naturalWidth: width, naturalHeight: height } = image;
          const enlarged = frozenPixelInspectionWidth(width, height);
          if (enlarged !== null) setInspection({ width, height, enlarged });
        }}
        onError={onError}
      />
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
}: {
  content: FrozenMediaContent;
  name: string;
}) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState(false);
  useEffect(() => {
    const bytes = decodeFrozenMediaBytes(content.base64);
    const source = URL.createObjectURL(
      new Blob([bytes], { type: content.mime }),
    );
    setUrl(source);
    setError(false);
    return () => URL.revokeObjectURL(source);
  }, [content]);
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
            src={url}
            aria-label={name}
            controls
            preload="metadata"
            onError={() => setError(true)}
          />
        ))
      )}
    </>
  );
}
