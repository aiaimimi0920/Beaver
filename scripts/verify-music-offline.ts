import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { z } from "zod";
import { offlineImage, runOffline } from "./lib/music-offline-run";
import { verifyTrace, verifyTakeTrace } from "./lib/music-trace";

const image = "beaver-music-test:wine10";
const hash = z.string().regex(/^[0-9a-f]{64}$/);
const file = z.object({
  path: z.string(),
  bytes: z.number().int().positive(),
  sha256: hash,
});
const rules = z.object({
  format: z.literal("beaver.music.inventory/1"),
  container: z.literal("Game.exe"),
  startup: z.string(),
  rules: z.array(file).min(1).max(2),
});
const artifacts = [
  "Game.exe",
  "beaver_music_godot.dll",
  "BEAVER-MUSIC-RULES.json",
  "BEAVER-MUSIC-NOTICES.txt",
];

function read(root: string, name: string) {
  const src = path.join(root, name);
  assert.equal(fs.realpathSync.native(src), src, "不接受重定向文件");
  assert(fs.lstatSync(src).isFile(), name);
  return fs.readFileSync(src);
}

function digest(bytes: Buffer) {
  return createHash("sha256").update(bytes).digest("hex");
}

// Only the embedded-PCK contract is supported. Stage four regular files in
// a new directory. Neither the project, host logs nor the oracle is mounted.
function stage(dir: string, expectedGame: string, expectedDll: string) {
  assert(/^C:[\\/]/i.test(dir), "请给出本机 C 盘绝对路径");
  const root = fs.realpathSync.native(dir);
  assert(/^C:\\/i.test(root) && !root.includes(","), "证据必须位于本机 C 盘");
  const proof = JSON.parse(read(root, "proof.json").toString("utf8"));
  const take = proof.release?.score === "res://music/opening.btake";
  if (!take)
    assert(proof.release?.cycles, "请用新版 verify:music 生成长程演奏回执");
  const inventory = JSON.parse(read(root, "inventory.json").toString("utf8"));
  const records = z.array(file).parse(inventory.files);
  const source = z
    .string()
    .parse(proof.bundle.path)
    .replace(/^\\\\\?\\/, "");
  assert(/^Beaver-game-[\w-]+$/.test(path.basename(source)));
  assert.equal(source, path.join(root, path.basename(source)));
  assert.equal(fs.realpathSync.native(source), source);
  assert.deepEqual(
    records.map((row) => row.path).sort(),
    [...artifacts, "import.log"].sort(),
  );
  const hashes: Record<string, string> = {};
  const run = fs.mkdtempSync(path.join(root, "offline-"));
  const game = path.join(run, "game");
  fs.mkdirSync(game);
  console.log("evidence:", run);
  for (const name of artifacts) {
    const bytes = read(source, name);
    const row = records.find((r) => r.path === name)!;
    assert.equal(bytes.length, row.bytes);
    hashes[name] = digest(bytes);
    assert.equal(hashes[name], row.sha256, name);
    fs.writeFileSync(path.join(game, name), bytes, { flag: "wx" });
  }
  assert.equal(
    hashes["Game.exe"],
    hash.parse(expectedGame),
    "Game.exe 摘要不符",
  );
  assert.equal(
    hashes["beaver_music_godot.dll"],
    hash.parse(expectedDll),
    "DLL 摘要不符",
  );
  const exe = read(game, "Game.exe");
  const manifest = rules.parse(
    JSON.parse(read(game, "BEAVER-MUSIC-RULES.json").toString("utf8")),
  );
  if (take) {
    assert.equal(manifest.rules.length, 1);
    assert.equal(manifest.startup, "music/opening.btake");
    assert.equal(proof.release.output.takeFrames, proof.reference.frames);
    assert.deepEqual(proof.release.beats, proof.reference.beats);
    assert.deepEqual(proof.release.bars, proof.reference.bars);
  }
  const ranges = manifest.rules.map((entry) => {
    if (take) assert.equal(entry.path, manifest.startup);
    else assert(/^music\/[a-z]+\.bmus$/.test(entry.path));
    const bytes = read(root, "MusicContract/" + entry.path);
    assert.equal(entry.bytes, bytes.length);
    assert.equal(entry.sha256, digest(bytes));
    const offset = exe.indexOf(bytes);
    assert(
      offset >= 0 && offset === exe.lastIndexOf(bytes),
      "包内乐谱位置不唯一",
    );
    const name = "res://" + entry.path;
    if (entry.path === manifest.startup) {
      assert.equal(name, proof.release.score);
      assert.equal(proof.release.sha256, entry.sha256);
    } else {
      assert.equal(name, "res://music/second.bmus");
      assert.equal(proof.release.secondSha256, entry.sha256);
    }
    return { ...entry, offset };
  });
  assert.equal(new Set(ranges.map((r) => r.path)).size, ranges.length);
  assert(ranges.some((r) => r.path === manifest.startup));
  assert.equal(ranges.length, proof.release.secondSha256 ? 2 : 1);
  assert.notEqual(manifest.startup, "music/device.bmus", "断网检查不使用声卡");
  return { run, game, hashes, ranges, release: proof.release, take };
}

function main() {
  const args = z
    .tuple([z.string().min(1), hash, hash])
    .parse(process.argv.slice(2));
  const oracle = stage(...args);
  const id = offlineImage(image);
  // Two 21-beat live/replay pairs instead of one 9-beat pair, plus
  // Wine cold boot and the two longer digest passes under strace.
  const seconds =
    oracle.release.score === "res://music/passage.bmus" ? 300 : 180;
  const trace = runOffline(oracle, id, seconds);
  fs.writeFileSync(path.join(oracle.run, "access.log"), trace, { flag: "wx" });
  const audit = oracle.take
    ? { mode: "take" as const, ...verifyTakeTrace(trace, oracle) }
    : { mode: "score" as const, ...verifyTrace(trace, oracle) };
  for (const warning of audit.warnings) console.warn(warning);
  const report = {
    image: id,
    network: "none",
    hashes: oracle.hashes,
    ...audit,
  };
  fs.writeFileSync(
    path.join(oracle.run, "offline.json"),
    JSON.stringify(report, null, 2),
    { flag: "wx" },
  );
  console.log("断网演奏与实际读取通过", report.host, report.scores);
  if (report.mode === "take") {
    console.log(
      "开场演奏自然结束，Windows 与 Wine 的节拍、乐段及混音统计一致。",
    );
    return;
  }
  console.log("Windows 与 Wine 的 1024 帧对照", report.comparison);
  console.log("全部入包乐谱的两轮演奏与重放对照", report.cycleComparisons);
  assert(
    report.floatBitExact,
    "跨宿主逐位检查失败，独立的断网演奏及误差证据已保存",
  );
}

main();
