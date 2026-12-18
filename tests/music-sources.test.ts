import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { gzipSync } from "node:zlib";
import { musicOrigins } from "../scripts/lib/music-notices";
import {
  archiveMembers,
  verifyRegistrySource,
} from "../scripts/lib/music-registry";

const crate = "sound-0.1.0";
const hash = (bytes: Buffer) =>
  createHash("sha256").update(bytes).digest("hex");

function entry(key: string, text: string, type = "0") {
  const header = Buffer.alloc(512);
  header.write(crate + "/" + key);
  header.write("0000644", 100);
  header.write(Buffer.byteLength(text).toString(8).padStart(11, "0"), 124);
  header.write(type, 156);
  header.write("ustar  ", 257);
  header.fill(32, 148, 156);
  const sum = header.reduce((a, b) => a + b, 0);
  header.write(sum.toString(8).padStart(6, "0") + "\0 ", 148);
  const data = Buffer.alloc(Math.ceil(Buffer.byteLength(text) / 512) * 512);
  data.write(text);
  return Buffer.concat([header, data]);
}

const manifest = entry("Cargo.toml", "[package]");
const code = "// 合成\n".repeat(80) + "pub fn play() {}";
const lib = entry("src/lib.rs", code);
const end = Buffer.alloc(1024);
const bundle = gzipSync(Buffer.concat([manifest, lib, end]));

test("music provenance rejects unmatched or unsupported Cargo archives", () => {
  assert.throws(
    () => archiveMembers(bundle, "0".repeat(64), crate),
    /Cargo.lock/,
  );
  for (const [parts, reason] of [
    [[manifest, manifest, end], /重复/],
    [[manifest, entry("alias", "", "2"), end], /不支持/],
    [[manifest, lib], /尾部/],
    [[manifest, end, lib], /尾部/],
  ] as const) {
    const bytes = gzipSync(Buffer.concat(parts));
    assert.throws(() => archiveMembers(bytes, hash(bytes), crate), reason);
  }
});

test("music provenance compares all unpacked crate files, not just Cargo.toml", async (t) => {
  const repo = await fs.realpath(".");
  const output = path.join(repo, "output");
  await fs.mkdir(output, { recursive: true });
  assert.equal(await fs.realpath(output), output);
  const root = await fs.mkdtemp(path.join(output, "music-sources-"));
  t.after(async () => {
    assert.equal(await fs.realpath(root), root);
    assert.equal(path.dirname(root), output);
    await fs.rm(root, { recursive: true });
  });
  const dir = path.join(root, "src", "test-index", crate);
  const cache = path.join(root, "cache", "test-index");
  await fs.mkdir(cache, { recursive: true });
  await fs.mkdir(path.join(dir, "src"), { recursive: true });
  await fs.writeFile(path.join(cache, crate + ".crate"), bundle);
  await fs.writeFile(path.join(dir, "Cargo.toml"), "[package]");
  await fs.writeFile(path.join(dir, ".cargo-ok"), '{"v":1}');
  const compare = () => verifyRegistrySource(dir, crate, hash(bundle));
  await assert.rejects(compare(), /缺少文件/);
  const source = path.join(dir, "src", "lib.rs");
  await fs.writeFile(source, code);
  assert.equal(await compare(), 2);
  await fs.writeFile(source, code.replace("play", "stop"));
  await assert.rejects(compare(), /不一致.*src\/lib.rs/);
  await fs.writeFile(source, code);
  await fs.writeFile(path.join(dir, "build.rs"), "fn main() {}");
  await assert.rejects(compare(), /不一致.*build.rs/);
});

test("source notes pin the catalog and identify the actual player and synth", async () => {
  const notes = await musicOrigins();
  const [catalog, inputs] = notes.split("Build inputs (");
  for (const item of [
    "resources/music/harbor.bmus",
    "resources/music/rain.bmus",
    "resources/music/godot/player.gd",
    "native/music/src/synth.rs",
    "native/music-godot/src/lib.rs",
  ]) {
    const line = hash(await fs.readFile(item)) + "  " + item;
    assert(inputs?.split("\n").includes(line));
    if (item.endsWith(".bmus")) assert(catalog?.split("\n").includes(line));
  }
  assert(!notes.includes(process.cwd()));
});
