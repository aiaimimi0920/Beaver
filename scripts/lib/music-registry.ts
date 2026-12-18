import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs/promises";
import path from "node:path";
import { gunzipSync } from "node:zlib";

// Only the regular-file layout emitted by Cargo for the pinned dependencies.
// Never extract an archive, or use an archive member name as a disk path.
// Unsupported tar features must fail closed on a dependency upgrade.
export function archiveMembers(
  archive: Buffer,
  checksum: string,
  crate: string,
) {
  assert.equal(
    createHash("sha256").update(archive).digest("hex"),
    checksum,
    "Cargo.lock 与缓存归档不符：" + crate,
  );
  const data = gunzipSync(archive, { maxOutputLength: 128 * 1024 * 1024 });
  const members = new Map<string, Buffer>();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let at = 0;
  while (at + 512 <= data.length && data[at]) {
    const header = data.subarray(at, at + 512);
    const nul = header.indexOf(0);
    const name = decoder.decode(header.subarray(0, nul));
    const size = header.toString("latin1", 124, 135);
    assert(
      nul > 0 &&
        nul < 100 &&
        header[156] === 48 &&
        header.toString("latin1", 257, 265) === "ustar  \0" &&
        header.subarray(345).every((n) => n === 0) &&
        /^[0-7]{11}$/.test(size) &&
        header[135] === 0 &&
        name.startsWith(crate + "/"),
      "不支持的 Cargo 归档条目：" + crate,
    );
    const key = name.slice(crate.length + 1);
    assert(!members.has(key), "重复的 Cargo 归档条目：" + name);
    at += 512;
    const length = Number.parseInt(size, 8);
    members.set(key, data.subarray(at, at + length));
    at += Math.ceil(length / 512) * 512;
  }
  assert(
    members.has("Cargo.toml") &&
      at + 1024 <= data.length &&
      data.subarray(at).every((n) => n === 0),
    "Cargo 归档尾部错误：" + crate,
  );
  return members;
}

export async function verifyRegistrySource(
  directory: string,
  crate: string,
  checksum: string,
) {
  const registry = path.resolve(directory, "../../..");
  const index = path.basename(path.dirname(directory));
  assert.equal(directory, path.join(registry, "src", index, crate));
  const cache = path.join(registry, "cache", index, crate + ".crate");
  const entries = archiveMembers(await fs.readFile(cache), checksum, crate);
  const count = entries.size;
  const compare = async (location: string, prefix: string) => {
    assert(
      !(await fs.lstat(location)).isSymbolicLink(),
      "不接受链接：" + location,
    );
    for (const entry of await fs.readdir(location, { withFileTypes: true })) {
      const file = path.join(location, entry.name);
      const key = prefix + entry.name;
      if (entry.isDirectory()) {
        await compare(file, key + "/");
        continue;
      }
      assert(entry.isFile(), "不接受非普通文件：" + file);
      if (key === ".cargo-ok") continue; // Cargo extraction marker only.
      const expected = entries.get(key);
      assert(
        expected && expected.equals(await fs.readFile(file)),
        "音乐依赖与锁定归档不一致：" + crate + "/" + key,
      );
      entries.delete(key);
    }
  };
  await compare(directory, "");
  assert.equal(entries.size, 0, "音乐依赖缺少文件：" + crate);
  return count;
}
