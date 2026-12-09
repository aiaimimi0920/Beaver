import assert from "node:assert/strict";
import test from "node:test";
import { decodeBase64Bytes } from "../src/shared/base64-bytes";

test("frozen media decoding preserves all byte values and payload length", () => {
  const original = Uint8Array.from(
    { length: 65537 },
    (_, index) => index & 255,
  );
  const encoded = Buffer.from(original).toString("base64");
  assert.deepEqual(decodeBase64Bytes(encoded), original);
});

test("frozen media retains atob padding, whitespace, and empty input handling", () => {
  for (const encoded of ["AP9/gA==", "AP9/gA", " \tAP9/\r\ngA==\f"]) {
    assert.deepEqual(
      decodeBase64Bytes(encoded),
      Uint8Array.of(0, 255, 127, 128),
    );
  }
  for (const encoded of ["", " \t\r\n\f"]) {
    assert.deepEqual(decodeBase64Bytes(encoded), new Uint8Array());
  }
});

test("frozen media keeps rejecting invalid Base64 rather than yielding partial bytes", () => {
  for (const encoded of ["A", "YQ=", "YQ===", "YW?j", "YQ--", "\u00a0YQ=="]) {
    assert.throws(() => decodeBase64Bytes(encoded), {
      name: "InvalidCharacterError",
    });
  }
});
