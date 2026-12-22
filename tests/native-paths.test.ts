import assert from "node:assert/strict";
import path from "node:path";
import { test } from "node:test";
import { nativeExecutableFromMetadata } from "../scripts/native-paths";

test("native release executable uses Cargo's configured output directory", () => {
  const target = path.resolve("isolated builds", "海狸", "target");
  const metadata = { target_directory: target };
  assert.equal(
    nativeExecutableFromMetadata(metadata, "win32"),
    path.join(target, "release", "Beaver.exe"),
  );
  assert.equal(
    nativeExecutableFromMetadata(metadata, "win32", "local-fast"),
    path.join(target, "local-fast", "Beaver.exe"),
  );
  assert.equal(
    nativeExecutableFromMetadata(metadata, "linux"),
    path.join(target, "release", "Beaver"),
  );
});

test("native release resolution rejects missing or relative Cargo output", () => {
  for (const metadata of [
    null,
    {},
    { target_directory: 123 },
    { target_directory: "" },
    { target_directory: "build/target" },
  ]) {
    assert.throws(
      () => nativeExecutableFromMetadata(metadata),
      /absolute target_directory/,
    );
  }
});
