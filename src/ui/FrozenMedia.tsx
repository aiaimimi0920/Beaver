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
          <img
            src={url}
            alt={name}
            style={{
              maxWidth: "100%",
              maxHeight: "32rem",
              objectFit: "contain",
            }}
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
