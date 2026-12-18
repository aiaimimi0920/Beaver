import { spawnSync } from "node:child_process";
import fs from "node:fs/promises";
import path from "node:path";
import {
  fingerprint,
  runtimeDir,
  runtimePath,
  receiptPath,
  noticePath,
} from "./lib/music-runtime";
import { musicNotices, musicOrigins } from "./lib/music-notices";

async function main() {
  if (process.platform !== "win32" || process.arch !== "x64") {
    console.warn("跳过游戏音乐运行库：当前仅支持 Windows x86_64。");
    return;
  }
  const sources = await musicOrigins();
  const result = spawnSync(
    "cargo",
    [
      "rustc",
      "--release",
      "--locked",
      "--lib",
      "-p",
      "beaver-music-godot",
      "--message-format=json-render-diagnostics",
      // Only the final cdylib. Do not change global RUSTFLAGS or relink
      // Beaver itself. Resolve sinf/expf inside the same game binary.
      "--",
      "-C",
      "target-feature=+crt-static",
    ],
    {
      stdio: ["ignore", "pipe", "inherit"],
      encoding: "utf8",
      windowsHide: true,
    },
  );
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error("音乐运行库构建失败");
  const messages = result.stdout
    .trim()
    .split("\n")
    .map((line) => JSON.parse(line));
  const artifact = messages.find(
    (item) =>
      item.reason === "compiler-artifact" &&
      item.target.name === "beaver_music_godot",
  );
  const file = artifact?.filenames.find(
    (name: string) => path.basename(name) === "beaver_music_godot.dll",
  );
  if (!file) throw new Error("没有找到 Windows 音乐运行库");
  const bytes = await fs.readFile(file);
  const notices = await musicNotices(
    bytes,
    messages
      .filter((m) => m.reason === "compiler-artifact")
      .map((m) => m.manifest_path),
  );
  const digest = await fingerprint(bytes, notices);
  if (!notices.includes(sources) || sources !== (await musicOrigins())) {
    throw new Error("音乐源码或依赖锁定文件在构建期间改变，请重新构建");
  }
  await fs.mkdir(runtimeDir, { recursive: true });
  await fs.writeFile(runtimePath, bytes);
  await fs.writeFile(noticePath, notices);
  await fs.writeFile(receiptPath, digest);
  console.log("Godot music runtime:", bytes.length, "bytes", digest);
}
void main();
