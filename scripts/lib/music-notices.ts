import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs/promises";
import path from "node:path";
import { parse } from "smol-toml";
import { verifyRegistrySource } from "./music-registry";
import { musicInputs } from "./music-runtime";

type Crate = { name: string; version: string; license?: string };
const sha = (data: Uint8Array) =>
  createHash("sha256").update(data).digest("hex");
const mplText = "resources/music/MPL-2.0.txt";
const registry = "registry+https://github.com/rust-lang/crates.io-index";

// Missing license files in the exact Cargo archives. The derive crate and
// the top-level nanoserde crate have the same upstream release commit.
export async function additionalNotice(
  pkg: Crate,
  manifest: string,
  manifests: string[],
) {
  if (
    pkg.license === "MPL-2.0" &&
    /^(godot(-[a-z]+)?|gdextension-api)$/.test(pkg.name)
  ) {
    const bytes = await fs.readFile(mplText);
    assert.equal(
      sha(bytes),
      "fab3dd6bdab226f1c08630b1dd917e11fcb4ec5e1e020e2c16f83a0a13863e85",
    );
    return { name: "LICENSE-MPL-2.0.txt", bytes };
  }
  if (
    pkg.name === "nanoserde-derive" &&
    pkg.version === "0.2.1" &&
    pkg.license === "MIT"
  ) {
    const parent = manifests.find(
      (p) => path.basename(path.dirname(p)) === "nanoserde-0.2.1",
    );
    assert.ok(parent);
    for (const file of [manifest, parent]) {
      const vcs = JSON.parse(
        await fs.readFile(
          path.join(path.dirname(file), ".cargo_vcs_info.json"),
          "utf8",
        ),
      );
      assert.equal(vcs.git.sha1, "85623c43b0876c23797c6046c8dea18dafa4e7ae");
    }
    const bytes = await fs.readFile(
      path.join(path.dirname(parent), "LICENSE-MIT"),
    );
    assert.equal(
      sha(bytes),
      "7ba57659687d080189c3f520bc032919d62f45270cbb84977560fa7ab6b24eee",
    );
    return { name: "LICENSE-MIT", bytes };
  }
}

export function archiveUrl(pkg: Crate) {
  return (
    "https://static.crates.io/crates/" +
    pkg.name +
    "/" +
    pkg.name +
    "-" +
    pkg.version +
    ".crate"
  );
}

export async function musicOrigins() {
  const sources = await fs.readFile("resources/music/SOURCES.txt", "utf8");
  const lines = sources.split("\n");
  const list = [
    "Build inputs (SHA-256, repository-relative; includes test sources):",
  ];
  for (const file of await musicInputs()) {
    const digest = sha(await fs.readFile(file));
    const record = digest + "  " + file;
    if (file.endsWith(".bmus")) {
      assert(lines.includes(record), "请先复核预设来源及摘要：" + file);
    }
    list.push(record);
  }
  return sources + "\n" + list.join("\n");
}

// Consume actual compiler-artifact records, including build tools and proc
// macros. Do not copy the host application's unrelated dependency inventory.
export async function musicNotices(binary: Buffer, manifests: string[]) {
  const lock = parse(await fs.readFile("Cargo.lock", "utf8"))
    .package as unknown as (Crate & { source?: string; checksum?: string })[];
  const inventory: string[] = [];
  const bodies = new Map<string, Buffer>();
  const append = (data: Buffer) => {
    const digest = sha(data);
    bodies.set(digest, data);
    return digest;
  };
  for (const file of [...new Set(manifests)].sort()) {
    const pkg = parse(await fs.readFile(file, "utf8"))
      .package as unknown as Crate;
    if (pkg.name === "beaver-music" || pkg.name === "beaver-music-godot") {
      const dir =
        pkg.name === "beaver-music" ? "native/music" : "native/music-godot";
      assert.equal(path.resolve(file), path.resolve(dir, "Cargo.toml"));
      continue;
    }
    const row = lock.find(
      (p) =>
        p.name === pkg.name &&
        p.version === pkg.version &&
        p.source === registry,
    );
    assert.ok(
      row?.checksum && pkg.license,
      "Unidentified music dependency: " + pkg.name,
    );
    const dir = path.dirname(file);
    const verified = await verifyRegistrySource(
      dir,
      pkg.name + "-" + pkg.version,
      row.checksum,
    );
    const texts: string[] = [];
    for (const entry of (await fs.readdir(dir, { withFileTypes: true })).sort(
      (a, b) => a.name.localeCompare(b.name),
    )) {
      if (
        entry.isFile() &&
        /^(licen[sc]e|copying|notice)([._-]|$)/i.test(entry.name)
      ) {
        texts.push(
          entry.name +
            " " +
            append(await fs.readFile(path.join(dir, entry.name))),
        );
      }
    }
    if (!texts.length) {
      const extra = await additionalNotice(pkg, file, manifests);
      assert.ok(extra, "Missing license for " + pkg.name);
      texts.push(extra.name + " " + append(extra.bytes));
    }
    inventory.push(
      [
        pkg.name + " " + pkg.version + " | " + pkg.license,
        archiveUrl(pkg),
        "Archive SHA-256: " + row.checksum,
        "Files compared with the locked archive: " + verified,
        ...texts,
      ].join("\n"),
    );
  }
  assert.ok(
    inventory.some((s) => s.startsWith("godot ")) &&
      inventory.some((s) => s.startsWith("sha2 ")),
  );
  const rust = (args: string[]) =>
    execFileSync("rustc", args, { encoding: "utf8", windowsHide: true }).trim();
  const std = path.join(rust(["--print", "sysroot"]), "share/doc/rust");
  for (const name of [
    "COPYRIGHT-library.html",
    ...(await fs.readdir(path.join(std, "licenses")))
      .sort()
      .map((v) => "licenses/" + v),
  ]) {
    inventory.push(
      "Rust standard library " +
        name +
        " " +
        append(await fs.readFile(path.join(std, name))),
    );
  }
  const header = [
    "Beaver Music | Windows x86_64 | beaver_music_godot.dll SHA-256: " +
      sha(binary),
    "Scope: this plugin, including build dependencies. Not the game engine, project or other plugins.",
    "The MPL-2.0 components are unmodified. Their Source Code Form is available free of charge",
    "at the exact archive URLs below. This executable distribution does not restrict your rights",
    "under the Mozilla Public License. License text follows the inventory, identified by SHA-256.",
    rust(["-Vv"]),
  ].join("\n");
  const contents = [...bodies].map(
    ([digest, data]) =>
      "--- " +
      digest +
      " ---\n" +
      new TextDecoder("utf-8", { fatal: true }).decode(data),
  );
  return Buffer.from(
    [header, await musicOrigins(), ...inventory, ...contents].join("\n\n") +
      "\n",
  );
}
