import assert from "node:assert/strict";
import test from "node:test";
import { validationEncoderDraft } from "../src/ui/validation/ValidationSettings";

test("unmodified FFmpeg follows the saved settings, and exact accepted drafts become clean", () => {
  const path = "C:/tools/ffmpeg.exe";
  assert.deepEqual(validationEncoderDraft(undefined, path), {
    value: path,
    dirty: false,
    conflict: false,
  });
  assert.deepEqual(validationEncoderDraft({ value: path, basedOn: "" }, path), {
    value: path,
    dirty: false,
    conflict: false,
  });
});

test("an unrelated settings update preserves a raw deliberate encoder change, including PATH", () => {
  const base = "C:/old/ffmpeg.exe";
  for (const value of ["", "D:/custom path/ffmpeg.exe"]) {
    assert.deepEqual(validationEncoderDraft({ value, basedOn: base }, base), {
      value,
      dirty: true,
      conflict: false,
    });
  }
});

test("a changed saved encoder preserves the unsaved draft but requires explicit review", () => {
  const value = "D:/my/ffmpeg.exe";
  const saved = "D:/record/ffmpeg.exe";
  assert.deepEqual(validationEncoderDraft({ value, basedOn: "" }, saved), {
    value,
    dirty: true,
    conflict: true,
  });
  assert.deepEqual(validationEncoderDraft({ value, basedOn: saved }, saved), {
    value,
    dirty: true,
    conflict: false,
  });
});
