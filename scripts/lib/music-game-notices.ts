import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { z } from "zod";
import { godotNotices, verifyGodotTemplate } from "./music-godot-template";

const manifestName = "export-manifest.json";
const dll = "beaver_music_godot.dll";
const notices = "BEAVER-MUSIC-NOTICES.txt";
const rules = "BEAVER-MUSIC-RULES.json";
const limits = new Map([
  ["Game.exe", 256 << 20],
  [dll, 4 << 20],
  [notices, 4 << 20],
  [rules, 4 << 20],
  ["import.log", 4 << 20],
]);
const sha = z.string().regex(/^[0-9a-f]{64}$/);
const record = z.strictObject({
  path: z.string(),
  bytes: z.number().int().positive(),
  sha256: sha,
});
const manifest = z.object({
  version: z.literal(2),
  platform: z.literal("Windows Desktop"),
  entry: z.literal("Game.exe"),
  sha256: sha,
  files: z.array(record).length(limits.size),
});
const inventory = z.object({
  format: z.literal("beaver.music.inventory/1"),
  container: z.literal("Game.exe"),
  provenance: z.object({
    pluginSha256: sha,
    noticesSha256: sha,
    rightsVerified: z.literal(false),
  }),
});

function digest(bytes: Buffer) {
  return createHash("sha256").update(bytes).digest("hex");
}

function parse(bytes: Buffer) {
  const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  assert(Buffer.from(text).equals(bytes), "清单必须使用 UTF-8 无 BOM");
  return JSON.parse(text);
}

function read(root: string, name: string, max: number) {
  const file = path.join(root, name);
  const stat = fs.lstatSync(file);
  assert(stat.isFile() && stat.size <= max, "非常规文件或过大：" + name);
  assert.equal(fs.realpathSync.native(file), file, "不接受重定向：" + name);
  const bytes = fs.readFileSync(file);
  assert.equal(bytes.length, stat.size, "读取期间文件大小改变：" + name);
  return bytes;
}

// Narrower than game.verifyExport: no extra plugins, external PCK, runtime
// libraries or project-specific files. Do not copy logs into the notices.
export function readMusicExport(root: string, expected: string) {
  const raw = read(root, manifestName, 64 << 10);
  const manifestSha256 = digest(raw);
  assert.equal(
    manifestSha256,
    sha.parse(expected.toLowerCase()),
    "导出清单摘要不符",
  );
  const data = manifest.parse(parse(raw));
  const names = [...limits.keys()].sort();
  assert.deepEqual(
    data.files.map((file) => file.path).sort(),
    names,
    "交付清单不匹配",
  );
  const entries = fs.readdirSync(root, { withFileTypes: true });
  assert(
    entries.every((entry) => entry.isFile()),
    "只支持平铺的普通文件",
  );
  assert.deepEqual(
    entries
      .map((entry) => entry.name)
      .filter((name) => name !== "export.log")
      .sort(),
    [...names, manifestName].sort(),
    "存在未声明或缺失的文件",
  );
  const files = new Map<string, Buffer>();
  const hashes = new Map<string, string>();
  for (const file of data.files) {
    const bytes = read(root, file.path, limits.get(file.path)!);
    assert.equal(bytes.length, file.bytes, "大小不符：" + file.path);
    assert.equal(digest(bytes), file.sha256, "摘要不符：" + file.path);
    files.set(file.path, bytes);
    hashes.set(file.path, file.sha256);
  }
  assert.equal(data.sha256, hashes.get("Game.exe"), "入口摘要不符");
  const { provenance } = inventory.parse(parse(files.get(rules)!));
  assert.equal(
    provenance.pluginSha256,
    hashes.get(dll),
    "规则清单与 DLL 不匹配",
  );
  assert.equal(
    provenance.noticesSha256,
    hashes.get(notices),
    "规则清单与插件声明不匹配",
  );
  const pluginNotices = files.get(notices)!;
  const header =
    "Beaver Music | Windows x86_64 | beaver_music_godot.dll SHA-256: " +
    provenance.pluginSha256 +
    "\n";
  assert(
    pluginNotices.subarray(0, header.length).equals(Buffer.from(header)),
    "声明与 DLL 不匹配",
  );
  return {
    manifestSha256,
    exe: files.get("Game.exe")!,
    pluginNotices,
    artifacts: data.files.filter((file) => file.path !== "import.log"),
  };
}

export function noticePacket(root: string, expected: string) {
  const { manifestSha256, exe, pluginNotices, artifacts } = readMusicExport(
    root,
    expected,
  );
  const host = verifyGodotTemplate(exe);
  const packet = godotNotices();
  packet.set(notices, pluginNotices);
  const index = {
    format: "beaver.music.notices/1",
    scope:
      "Godot Windows release template and Beaver Music plugin notices only",
    rightsVerified: false,
    runtimeVerified: false,
    requiresReview: [
      "project and score rights",
      "third-party terms",
      "compiler and SDK redistribution",
    ],
    manifestSha256,
    host,
    artifacts,
    documents: Array.from(packet, ([name, bytes]) => ({
      path: name,
      bytes: bytes.length,
      sha256: digest(bytes),
    })),
  };
  packet.set("index.json", Buffer.from(JSON.stringify(index, null, 2) + "\n"));
  return packet;
}

export function checkPacket(dir: string, packet: Map<string, Buffer>) {
  const entries = fs.readdirSync(dir, { withFileTypes: true });
  const expected = new Set(
    [...packet.keys()].map((name) => name.split("/")[0]!),
  );
  assert.deepEqual(
    entries.map((entry) => entry.name).sort(),
    [...expected].sort(),
    "许可目录清单不符",
  );
  for (const entry of entries) {
    if (packet.has(entry.name)) continue;
    assert(entry.isDirectory(), "Godot 许可目录不能是链接");
    const folder = path.join(dir, entry.name);
    assert.equal(fs.realpathSync.native(folder), folder);
    const names = [...packet.keys()].filter((name) =>
      name.startsWith(entry.name + "/"),
    );
    assert.deepEqual(
      fs.readdirSync(folder).sort(),
      names.map((i) => path.basename(i)).sort(),
      "Godot 许可目录清单不符",
    );
  }
  for (const [name, bytes] of packet) {
    assert(
      read(dir, name, bytes.length).equals(bytes),
      "许可材料不符：" + name,
    );
  }
}

export function writePacket(parent: string, packet: Map<string, Buffer>) {
  const out = fs.mkdtempSync(path.join(parent, "music-notices-"));
  // The index is last. Never merge with or overwrite an earlier packet.
  for (const [name, bytes] of packet) {
    const target = path.join(out, name);
    const folder = path.dirname(target);
    if (folder !== out && !fs.existsSync(folder)) fs.mkdirSync(folder);
    assert.equal(fs.realpathSync.native(folder), folder);
    fs.writeFileSync(target, bytes, { flag: "wx" });
  }
  checkPacket(out, packet);
  return out;
}
