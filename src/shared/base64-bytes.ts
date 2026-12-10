export function decodeBase64Bytes(base64: string) {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index++) {
    bytes[index] = binary.charCodeAt(index);
  }
  return bytes;
}

const LARGE_DOWNLOAD_BASE64 = 1024 * 1024;

type NativeBase64 = (
  value: string,
  options: { lastChunkHandling: "strict" },
) => Uint8Array<ArrayBuffer>;

/** Only explicit, large downloads opt into the strict native fast path. */
export function decodeLargeBase64Download(base64: string) {
  if (base64.length >= LARGE_DOWNLOAD_BASE64) {
    const native = (
      Uint8Array as Uint8ArrayConstructor & { fromBase64?: NativeBase64 }
    ).fromBase64;
    if (typeof native === "function") {
      try {
        return native(base64, { lastChunkHandling: "strict" });
      } catch {
        // Old bridges may return a non-canonical value atob still accepts.
        // Preserve its bytes, or the original error if it rejects the input.
      }
    }
  }
  return decodeBase64Bytes(base64);
}
