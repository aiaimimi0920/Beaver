// Read-only audit of a completed nightbar.sh run. The separate Rust checker
// verifies the controls, replay and state transitions, not file access.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { verifyMusicReads } from "./lib/music-trace";

const digest = (data: Uint8Array) =>
  createHash("sha256").update(data).digest("hex");

function read(root: string, name: string, max: number) {
  const file = path.join(root, name);
  assert.equal(fs.realpathSync.native(file), file);
  const stat = fs.lstatSync(file);
  assert(stat.isFile() && stat.size > 0 && stat.size <= max, name);
  return fs.readFileSync(file);
}

function local(name: string) {
  assert(/^C:\\/i.test(name), "请给出本机 C 盘绝对目录");
  assert.equal(fs.realpathSync.native(name), name);
  return name;
}

function main() {
  const [gameDir, runDir, gameHash, dllHash] = process.argv.slice(2);
  assert(
    gameDir && runDir && gameHash && dllHash,
    "需要隔离游戏目录、输出目录、可信 Game.exe 和 DLL 的摘要",
  );
  const game = local(gameDir);
  const out = local(runDir);
  const header = read(path.dirname(out), path.basename(out) + ".log", 65536)
    .toString("utf8")
    .replaceAll("\r\n", "\n");
  // /proc/net/dev precedes the four checksums. xdotool later prints
  // "Position:" and "Geometry:", which are not network devices.
  const lines = header.split("\n");
  assert.match(lines[0]!, /^Inter-\|/);
  assert.match(lines[1]!, /^\s*face \|bytes/);
  assert.match(lines[2]!, /^\s*lo:(?:\s+0){16}\s*$/);
  assert.equal(
    lines.findIndex((s) => /^[0-9a-f]{64}  \/game\//.test(s)),
    3,
  );
  const exe = read(game, "Game.exe", 128 << 20);
  const rules = read(game, "BEAVER-MUSIC-RULES.json", 65536);
  const hashes = {
    "Game.exe": digest(exe),
    "beaver_music_godot.dll": digest(
      read(game, "beaver_music_godot.dll", 4 << 20),
    ),
    "BEAVER-MUSIC-RULES.json": digest(rules),
    "BEAVER-MUSIC-NOTICES.txt": digest(
      read(game, "BEAVER-MUSIC-NOTICES.txt", 4 << 20),
    ),
  };
  assert.equal(hashes["Game.exe"], gameHash.toLowerCase());
  assert.equal(hashes["beaver_music_godot.dll"], dllHash.toLowerCase());
  assert.equal(header.trimEnd().split("\n").at(-1), "NIGHTBAR_OK");
  assert.equal(
    lines.filter((l) => /^[0-9a-f]{64}  \/game\//.test(l)).length,
    4,
  );
  for (const [file, hash] of Object.entries(hashes))
    assert(lines.includes(hash + "  /game/" + file), file);
  const take = read(out, "export.btake", 256 << 10);
  assert(lines.includes(digest(take) + "  /out/export.btake"));
  const manifest = JSON.parse(rules.toString("utf8"));
  const score = JSON.parse(take.toString("utf8"));
  assert.equal(score.format, "beaver.take/1");
  const bytes = Buffer.from(score.source, "utf8");
  const name = "music/nightbar.bmus";
  const entry = { path: name, sha256: digest(bytes), bytes: bytes.length };
  assert.equal(score.revision, entry.sha256);
  assert.equal(manifest.startup, name);
  assert.deepEqual(manifest.rules, [entry]);
  assert.equal(
    manifest.provenance.pluginSha256,
    hashes["beaver_music_godot.dll"],
  );
  assert.equal(
    manifest.provenance.noticesSha256,
    hashes["BEAVER-MUSIC-NOTICES.txt"],
  );
  const offset = exe.indexOf(bytes);
  assert(
    offset >= 0 && offset === exe.lastIndexOf(bytes),
    "找不到唯一入包位置",
  );
  const trace = read(out, "access.log", 128 << 20);
  assert(lines.includes(digest(trace) + "  /out/access.log"), "跟踪记录不完整");
  const access = verifyMusicReads(trace.toString("utf8"), {
    hashes,
    ranges: [{ ...entry, offset }],
  });
  const report = {
    hashes,
    take: digest(take),
    trace: digest(trace),
    ...access,
  };
  fs.writeFileSync(
    path.join(out, "reads.json"),
    JSON.stringify(report, null, 2),
    { flag: "wx" },
  );
  console.log(
    access.scores,
    access.files["/game/Game.exe"],
    access.files["/game/beaver_music_godot.dll"],
  );
}

main();
