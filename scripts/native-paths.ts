import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import path from "node:path";

export function nativeExecutableFromMetadata(
  metadata: unknown,
  platform = process.platform,
): string {
  assert.ok(
    typeof metadata === "object" &&
      metadata !== null &&
      "target_directory" in metadata &&
      typeof metadata.target_directory === "string" &&
      path.isAbsolute(metadata.target_directory),
    "Cargo metadata must include an absolute target_directory",
  );
  return path.join(
    metadata.target_directory,
    "release",
    platform === "win32" ? "Beaver.exe" : "Beaver",
  );
}

export function nativeExecutable(root: string): string {
  const metadata: unknown = JSON.parse(
    execFileSync(
      "cargo",
      [
        "metadata",
        "--locked",
        "--offline",
        "--no-deps",
        "--format-version",
        "1",
      ],
      { cwd: root, encoding: "utf8", windowsHide: true },
    ),
  );
  return nativeExecutableFromMetadata(metadata);
}
