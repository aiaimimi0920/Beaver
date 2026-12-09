import assert from "node:assert/strict";
import test from "node:test";
import {
  deliveryFullBase64,
  deliveryTextPreview,
  deliveryVerifiedTextPrefix,
} from "../src/ui/asset-task/delivery-text-preview";

const limit = 512 * 1024;
const truncated = "\n[预览已截断，请下载完整文件]";
const encoded = (text: string) => Buffer.from(text, "utf8").toString("base64");

test("short UTF-8 and each Base64 padding width retain the exact text", () => {
  for (const text of ["", "a", "bc", "def", "画面与说明 🐾", "\ufeff首行"]) {
    assert.equal(
      deliveryTextPreview(encoded(text)),
      new TextDecoder().decode(Buffer.from(text, "utf8")),
    );
  }
});

test("the preview truncation label is based on decoded length, not Base64 length", () => {
  const full = "a".repeat(limit);
  assert.equal(deliveryTextPreview(encoded(full)), full);
  for (const tail of ["a", "ab", "abc"])
    assert.equal(deliveryTextPreview(encoded(full + tail)), full + truncated);
});

test("truncate only the incomplete trailing UTF-8 codepoint, not real replacement characters", () => {
  const beginning = "a".repeat(limit - 4);
  const result = deliveryTextPreview(
    Buffer.concat([
      Buffer.from(beginning),
      Buffer.from([0xff]),
      Buffer.from("🐾"),
      Buffer.from(" undisplayed body"),
    ]).toString("base64"),
  );
  assert.equal(result, beginning + "\uFFFD" + truncated);
});

test("a malformed tail, padding position or pad bits are rejected even outside the view", () => {
  const body = encoded("a".repeat(limit + 16));
  for (const value of [
    "YQ",
    "YQ =",
    "Y=Q=",
    "YR==",
    "YWJ=",
    body.slice(0, -4) + "AQ-A",
    body.slice(0, -4) + "YR==",
  ]) {
    assert.throws(() => deliveryTextPreview(value), /Base64/);
  }
});

test("16 MiB is checked against decoded length including the last padding", () => {
  const cap = 16 * 1024 * 1024;
  const width = Math.ceil(cap / 3) * 4;
  const prefix = "A".repeat(width - 2);
  const actual = deliveryTextPreview(prefix + "==");
  assert.equal(actual.length, limit + truncated.length);
  assert.equal(actual.charCodeAt(limit - 1), 0);
  assert.throws(() => deliveryTextPreview(prefix + "A="), /16 MiB/);
  assert.throws(() => deliveryTextPreview(prefix + "AA"), /16 MiB/);
});

const prefix = (text: string, totalBytes: number) => ({
  kind: "verifiedTextPrefix",
  path: "log/example.txt",
  sha256: "a".repeat(64),
  totalBytes,
  verifiedPrefixBase64: encoded(text),
});

test("native prefix output describes the exact original size and only the displayed bytes", () => {
  const short = "合成";
  assert.equal(deliveryVerifiedTextPrefix(prefix(short, 6)), short);
  const body = "a".repeat(limit);
  assert.equal(
    deliveryVerifiedTextPrefix(prefix(body, limit + 1)),
    body + truncated,
  );
  assert.throws(
    () => deliveryVerifiedTextPrefix(prefix(body + "x", limit + 1)),
    /512 KiB/,
  );
  for (const receipt of [
    prefix(short, 5),
    prefix(short, 7),
    prefix(short, 16 * 1024 * 1024 + 1),
    { ...prefix(short, 6), totalBytes: "6" },
    { ...prefix(short, 6), kind: "full" },
    { ...prefix(short, 6), base64: encoded(short) },
    { ...prefix(short, 6), verifiedPrefixBase64: "YR==" },
  ])
    assert.throws(() => deliveryVerifiedTextPrefix(receipt));
});

test("download and image decoding require a full receipt rather than a prefix", () => {
  const full = { path: "item.log", sha256: "a".repeat(64), base64: "YQ==" };
  assert.equal(deliveryFullBase64(full), full.base64);
  assert.throws(() => deliveryFullBase64(prefix("a", 1)), /完整回执/);
  assert.throws(
    () => deliveryFullBase64({ ...prefix("a", 1), base64: "YQ==" }),
    /完整回执/,
  );
});
