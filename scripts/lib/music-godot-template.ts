import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

// Exact upstream Windows release member, not the editor or the full TPZ.
// The PE section layout and the two original words below belong to this
// particular digest. A new Godot release requires a separate reviewed pin.
const version = "4.5.1";
const commit = "f62fdbde15035c5576dad93e586201f4d41ef0cb";
const template = {
  version,
  commit,
  source: "https://github.com/godotengine/godot/tree/" + commit,
  archive:
    "https://downloads.godotengine.org/?version=4.5.1&flavor=stable&slug=export_templates.tpz&platform=templates",
  member: "templates/windows_release_x86_64.exe",
  bytes: 96725504,
  sha256: "78ccc576e8f8bffd7ef6ad6f36ebd72a41e609a1052225a55b3407c96ea84065",
} as const;
const licenses = {
  "LICENSE.txt":
    "b0435e3b3e4e55238f05f4b306f30524a1b2e20147810d436eaa554fa6855c80",
  "COPYRIGHT.txt":
    "2039020f520ebd55592070ede2ef38dfbc28a6550140008da004143872789e5d",
  "AUTHORS.md":
    "a7e071854c78bbf53191277aec4cee716467ef34723a9d805fba734df1e03a00",
};

export function godotNotices() {
  const files = new Map<string, Buffer>();
  const root = path.join("resources/music/godot-notices", version);
  for (const [name, expected] of Object.entries(licenses)) {
    const bytes = fs.readFileSync(path.join(root, name));
    assert.equal(
      createHash("sha256").update(bytes).digest("hex"),
      expected,
      "Godot 许可原文与固定提交不符：" + name,
    );
    files.set("Godot-" + version + "/" + name, bytes);
  }
  return files;
}

export function verifyGodotTemplate(exe: Buffer) {
  const start = template.bytes;
  const size = exe.length - start;
  // Godot 4.5.1 platform/windows/export/export_plugin.cpp:
  // fixup_embedded_pck sets VirtualSize to 8 (already 8 in this template),
  // SizeOfRawData and PointerToRawData. Validate both before normalizing.
  const words = 512 + 16;
  assert(
    size > 112 + 12 &&
      exe.readUInt32LE(words) === size &&
      exe.readUInt32LE(words + 4) === start &&
      exe.subarray(-4).equals(Buffer.from("GDPC")) &&
      exe.readBigUInt64LE(exe.length - 12) === BigInt(size - 12),
    "不是受支持的 Windows 内嵌 PCK 布局",
  );
  assert(
    exe.subarray(start, start + 4).equals(Buffer.from("GDPC")) &&
      exe.readUInt32LE(start + 4) === 3 &&
      exe.readUInt32LE(start + 8) === 4 &&
      exe.readUInt32LE(start + 12) === 5 &&
      exe.readUInt32LE(start + 16) === 1 &&
      exe.readUInt32LE(start + 20) === 2,
    "需要 Godot 4.5.1 未加密、非稀疏的 v3 包",
  );
  const actual = createHash("sha256")
    .update(exe.subarray(0, words))
    .update(Buffer.from("0002000000387e05", "hex"))
    .update(exe.subarray(words + 8, start))
    .digest("hex");
  assert.equal(actual, template.sha256, "Godot 4.5.1 Windows x64 模板摘要不符");
  return template;
}
