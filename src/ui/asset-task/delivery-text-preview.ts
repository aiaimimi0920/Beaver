const PREVIEW_BYTES = 512 * 1024;
// Match the native bound for a full inline candidate read. This is not its SHA check.
const MAX_INLINE_BYTES = 16 * 1024 * 1024;
const ALPHABET =
  "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const TRUNCATED = "\n[预览已截断，请下载完整文件]";

/** Validate the full native Base64 response, but copy only the visible prefix. */
export function deliveryTextPreview(value: string): string {
  if (typeof value !== "string" || value.length % 4 !== 0)
    throw new Error("文件回执中的 Base64 无效。");
  const padding = value.endsWith("==") ? 2 : value.endsWith("=") ? 1 : 0;
  const size = (value.length / 4) * 3 - padding;
  if (size > MAX_INLINE_BYTES)
    throw new Error("文件回执超过 16 MiB 读取上限。");
  if (
    value.indexOf("=") !== (padding ? value.length - padding : -1) ||
    /[^A-Za-z0-9+/=]/.test(value) ||
    (padding &&
      (ALPHABET.indexOf(value.charAt(value.length - padding - 1)) &
        ((1 << (padding * 2)) - 1)) !==
        0)
  )
    throw new Error("文件回执中的 Base64 无效。");

  // Base64 groups decode three bytes; drop at most two excess bytes from
  // the last group. No byte buffer for the undisplayed suffix is allocated.
  const length = Math.min(size, PREVIEW_BYTES);
  const binary = atob(value.slice(0, Math.ceil(length / 3) * 4));
  const bytes = new Uint8Array(length);
  for (let i = 0; i < length; i++) bytes[i] = binary.charCodeAt(i);
  const truncated = size > length;
  // A cut multibyte codepoint isn't an invalid character in the original.
  const text = new TextDecoder().decode(bytes, { stream: truncated });
  return truncated ? text + TRUNCATED : text;
}
