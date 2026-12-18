import { createHash } from "node:crypto";
import fs from "node:fs/promises";
import path from "node:path";

export const runtimeDir = "output/music-addon";
export const runtimePath = path.join(runtimeDir, "beaver_music_godot.dll");
export const receiptPath = path.join(runtimeDir, "build.sha256");
export const noticePath = path.join(runtimeDir, "music-notices.txt");

export async function musicInputs() {
  const inputs = [
    "Cargo.toml",
    "Cargo.lock",
    "scripts/build-music.ts",
    "scripts/lib/music-runtime.ts",
    "scripts/lib/music-registry.ts",
    "scripts/lib/music-notices.ts",
    "scripts/lib/nightbar-music.ts",
    "resources/music/MPL-2.0.txt",
    "resources/music/SOURCES.txt",
    "resources/music/godot/player.gd",
    "resources/music/godot/beaver_music.gdextension",
  ];
  for (const name of (await fs.readdir("resources/music")).sort()) {
    if (name.endsWith(".bmus")) inputs.push("resources/music/" + name);
  }
  for (const root of ["native/music", "native/music-godot"]) {
    inputs.push(path.join(root, "Cargo.toml"));
    const src = path.join(root, "src");
    const paths = await fs.readdir(src, { recursive: true });
    for (const file of paths.sort()) {
      if (file.endsWith(".rs")) inputs.push(path.join(src, file));
    }
  }
  return inputs.map((file) => file.split(path.sep).join("/"));
}

// The UI-only build must not invoke Cargo or embed a stale native plugin.
export async function fingerprint(binary: Uint8Array, notices: Uint8Array) {
  const hash = createHash("sha256");
  for (const file of await musicInputs()) {
    const bytes = await fs.readFile(file);
    hash
      .update(file)
      .update("\0")
      .update(String(bytes.length))
      .update("\0")
      .update(bytes);
  }
  return hash
    .update(String(binary.length))
    .update("\0")
    .update(binary)
    .update(notices)
    .digest("hex");
}

export async function musicRuntime() {
  const empty = { bytes: new Uint8Array(), notices: new Uint8Array() };
  if (process.platform !== "win32" || process.arch !== "x64") return empty;
  try {
    const receipt = await fs.readFile(receiptPath, "utf8");
    const bytes = await fs.readFile(runtimePath);
    const notices = await fs.readFile(noticePath);
    if (notices.length && (await fingerprint(bytes, notices)) === receipt)
      return { bytes, notices };
    console.warn(
      "音乐运行库与当前源码不匹配，未启用游戏接入。请先运行 npm run build:music。",
    );
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
  }
  return empty;
}
