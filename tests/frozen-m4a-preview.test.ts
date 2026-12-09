import assert from "node:assert/strict";
import test from "node:test";
import { frozenMediaSchemas } from "../src/shared/frozen-media";
import { ObjectAttemptFile } from "../src/ui/object-tasks/object-attempt-file";
import { ObjectVersionFile } from "../src/ui/object-preview/object-version-file";

const file = { path: "tracks/主题.M4A", sha256: "a".repeat(64) };
const content = { kind: "audio", mime: "audio/mp4", base64: "AP+A" };
const versionScope = { projectId: "p", objectId: "song", versionId: "v1" };
const attemptScope = { projectId: "p", runId: "r1", attemptId: "a1" };

test("the version and checkpoint readers accept the exact frozen M4A response", async () => {
  const request = { ...versionScope, ...file };
  const version = new ObjectVersionFile(async (method, input) => {
    assert.equal(method, "object.versionFile");
    assert.deepEqual(input, request);
    return { request, byteCount: 3, content };
  });
  await version.open(request);
  assert.deepEqual(version.getSnapshot().response, {
    request,
    byteCount: 3,
    content,
  });

  const target = { ...attemptScope, ...file, checkpoint: "output" };
  const attempt = new ObjectAttemptFile(attemptScope, async (method, input) => {
    assert.equal(method, "objectTask.attemptFile");
    assert.deepEqual(input, target);
    return { request: target, byteCount: 3, content };
  });
  await attempt.open("output", file.path, file.sha256);
  assert.deepEqual(attempt.getSnapshot().response, {
    request: target,
    byteCount: 3,
    content,
  });
});

test("M4A preview does not change the existing type and encoded size limits", () => {
  for (const limit of [1024 * 1024, 8 * 1024 * 1024]) {
    const [image, audio] = frozenMediaSchemas(limit);
    for (const mime of ["audio/wav", "audio/mpeg", "audio/ogg", "audio/flac"]) {
      assert.equal(audio.safeParse({ ...content, mime }).success, true);
    }
    assert.equal(
      image.safeParse({ ...content, kind: "image", mime: "image/png" }).success,
      true,
    );
    for (const mime of ["video/mp4", "text/html", "application/octet-stream"]) {
      assert.equal(audio.safeParse({ ...content, mime }).success, false);
    }
    assert.equal(
      audio.safeParse({ ...content, base64: "bad_==" }).success,
      false,
    );
    const oversizedBase64 = "AAAA".repeat(Math.ceil(limit / 3) + 1);
    assert.equal(
      audio.safeParse({ ...content, base64: oversizedBase64 }).success,
      false,
    );
  }
});
