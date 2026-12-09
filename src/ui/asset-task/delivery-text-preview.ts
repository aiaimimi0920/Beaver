import { z } from "zod";

const PREVIEW_BYTES = 512 * 1024;
// Match the native bound for a full inline candidate read. This is not its SHA check.
const MAX_INLINE_BYTES = 16 * 1024 * 1024;
const ALPHABET =
  "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const TRUNCATED = "\n[预览已截断，请下载完整文件]";

const prefixReceipt = z.strictObject({
  kind: z.literal("verifiedTextPrefix"),
  path: z.string(),
  sha256: z.string().regex(/^[a-f0-9]{64}$/),
  totalBytes: z.number().int().min(0).max(MAX_INLINE_BYTES),
  verifiedPrefixBase64: z.string(),
});

function base64Length(value: string, max: number): number {
  if (typeof value !== "string" || value.length % 4 !== 0)
    throw new Error("文件回执中的 Base64 无效。");
  const padding = value.endsWith("==") ? 2 : value.endsWith("=") ? 1 : 0;
  const size = (value.length / 4) * 3 - padding;
  if (size > max)
    throw new Error(
      max === MAX_INLINE_BYTES
        ? "文件回执超过 16 MiB 读取上限。"
        : "文件回执超过 512 KiB 预览上限。",
    );
  if (
    value.indexOf("=") !== (padding ? value.length - padding : -1) ||
    /[^A-Za-z0-9+/=]/.test(value) ||
    (padding &&
      (ALPHABET.indexOf(value.charAt(value.length - padding - 1)) &
        ((1 << (padding * 2)) - 1)) !==
        0)
  )
    throw new Error("文件回执中的 Base64 无效。");
  return size;
}

function decodeText(value: string, size: number, fullSize: number): string {
  // Base64 groups decode three bytes; drop at most two excess bytes from
  // the last group. No byte buffer for the undisplayed suffix is allocated.
  const length = Math.min(size, PREVIEW_BYTES);
  const binary = atob(value.slice(0, Math.ceil(length / 3) * 4));
  const bytes = new Uint8Array(length);
  for (let i = 0; i < length; i++) bytes[i] = binary.charCodeAt(i);
  const truncated = fullSize > length;
  // A cut multibyte codepoint isn't an invalid character in the original.
  const text = new TextDecoder().decode(bytes, { stream: truncated });
  return truncated ? text + TRUNCATED : text;
}

/** Older bridges still return the complete Base64 file. */
export function deliveryTextPreview(value: string): string {
  const size = base64Length(value, MAX_INLINE_BYTES);
  return decodeText(value, size, size);
}

export function deliveryVerifiedTextPrefix(raw: unknown): string {
  const parsed = prefixReceipt.safeParse(raw);
  if (!parsed.success) throw new Error("冻结文本的预览回执无效。");
  const { verifiedPrefixBase64, totalBytes } = parsed.data;
  const size = base64Length(verifiedPrefixBase64, PREVIEW_BYTES);
  if (size !== Math.min(PREVIEW_BYTES, totalBytes))
    throw new Error("冻结文本的预览字节数不匹配。");
  return decodeText(verifiedPrefixBase64, size, totalBytes);
}

/** A partial receipt must never be used as a complete file or download. */
export function deliveryFullBase64(file: object): string {
  if (
    ("kind" in file && file.kind === "verifiedTextPrefix") ||
    "verifiedPrefixBase64" in file ||
    !("base64" in file) ||
    typeof file.base64 !== "string"
  )
    throw new Error("冻结文件的完整回执无效。");
  return file.base64;
}
