import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import test, { type TestContext } from "node:test";
import {
  checkPacket,
  noticePacket,
  readMusicExport,
  writePacket,
} from "../scripts/lib/music-game-notices";
import {
  godotNotices,
  verifyGodotTemplate,
} from "../scripts/lib/music-godot-template";

const digest = (data: string) =>
  createHash("sha256").update(data).digest("hex");

function directory(t: TestContext) {
  const output = path.join(fs.realpathSync.native("."), "output");
  fs.mkdirSync(output, { recursive: true });
  assert.equal(fs.realpathSync.native(output), output);
  const root = fs.mkdtempSync(path.join(output, "notice-test-"));
  t.after(() => {
    assert.equal(fs.realpathSync.native(root), root);
    assert.equal(path.dirname(root), output);
    fs.rmSync(root, { recursive: true });
  });
  return root;
}

// These tiny files exercise export binding only. They must never authorize
// a host notice packet, even when all of their manifest hashes match.
function exportFixture(root: string, plugin = "plugin", oldHeader = false) {
  const dll = digest(plugin);
  const header = oldHeader ? digest("old") : dll;
  const notice =
    "Beaver Music | Windows x86_64 | beaver_music_godot.dll SHA-256: " +
    header +
    "\n";
  const files = {
    "Game.exe": "MZ-not-a-template",
    "beaver_music_godot.dll": plugin,
    "BEAVER-MUSIC-NOTICES.txt": notice,
    "BEAVER-MUSIC-RULES.json": JSON.stringify({
      format: "beaver.music.inventory/1",
      container: "Game.exe",
      provenance: {
        pluginSha256: dll,
        noticesSha256: digest(notice),
        rightsVerified: false,
      },
    }),
    "import.log": "private",
  };
  const manifest = {
    version: 2,
    platform: "Windows Desktop",
    entry: "Game.exe",
    sha256: digest(files["Game.exe"]),
    files: Object.entries(files).map(([name, data]) => {
      fs.writeFileSync(path.join(root, name), data);
      return {
        path: name,
        bytes: Buffer.byteLength(data),
        sha256: digest(data),
      };
    }),
  };
  const raw = JSON.stringify(manifest);
  fs.writeFileSync(path.join(root, "export-manifest.json"), raw);
  return digest(raw);
}

test("music notices require an independent manifest pin and the exact delivered files", (t) => {
  const root = directory(t);
  const expected = exportFixture(root);
  const data = readMusicExport(root, expected.toUpperCase());
  assert.equal(data.artifacts.length, 4);
  assert(!data.artifacts.some((file) => file.path.endsWith(".log")));
  assert.throws(() => noticePacket(root, expected), /内嵌 PCK/);
  fs.writeFileSync(path.join(root, "beaver_music_godot.dll"), "other!");
  assert.throws(() => readMusicExport(root, expected), /摘要不符.*dll/);
  const updated = exportFixture(root, "other!");
  assert.throws(() => readMusicExport(root, expected), /导出清单摘要不符/);
  fs.writeFileSync(path.join(root, "another.dll"), "more");
  assert.throws(() => readMusicExport(root, updated), /未声明/);
});

test("a stale plugin header cannot be fixed by recomputing the two manifests", (t) => {
  const root = directory(t);
  const expected = exportFixture(root, "new", true);
  assert.throws(() => readMusicExport(root, expected), /声明与 DLL 不匹配/);
});

test("a matching pack version is not a trusted Godot executable", () => {
  const start = 96725504;
  const size = 160;
  const exe = Buffer.alloc(start + size);
  exe.write("MZ");
  exe.write("pck", 512);
  exe.writeUInt32LE(size, 528);
  exe.writeUInt32LE(start, 532);
  exe.write("GDPC", start);
  [3, 4, 5, 1, 2].forEach((word, i) =>
    exe.writeUInt32LE(word, start + 4 * (i + 1)),
  );
  exe.writeBigUInt64LE(BigInt(size - 12), exe.length - 12);
  exe.write("GDPC", exe.length - 4);
  assert.throws(() => verifyGodotTemplate(exe), /模板摘要不符/);
  exe.writeUInt32LE(2, start + 16);
  assert.throws(() => verifyGodotTemplate(exe), /需要 Godot 4.5.1/);
  exe.writeUInt32LE(1, start + 16);
  for (const pos of [528, 532, exe.length - 12, exe.length - 4]) {
    const before = exe[pos]!;
    exe[pos] = before ^ 1;
    assert.throws(() => verifyGodotTemplate(exe), /内嵌 PCK/);
    exe[pos] = before;
  }
});

test("independent packets preserve the three exact upstream texts and reject edits and extras", (t) => {
  const parent = directory(t);
  const packet = godotNotices();
  assert.equal(packet.size, 3);
  const dir = writePacket(parent, packet);
  const second = writePacket(parent, packet);
  assert.notEqual(dir, second);
  const sub = path.join(dir, "Godot-4.5.1");
  const text = path.join(sub, "LICENSE.txt");
  assert.match(fs.readFileSync(text, "utf8"), /Permission is hereby granted/);
  fs.writeFileSync(text, "short");
  assert.throws(() => checkPacket(dir, packet), /许可材料不符/);
  checkPacket(second, packet);
  fs.writeFileSync(path.join(sub, "extra.txt"), "extra");
  assert.throws(() => checkPacket(dir, packet), /Godot 许可目录清单不符/);
});
