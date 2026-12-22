import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { nativeExecutable } from "./native-paths";
import { readProductVersion } from "./product-version";
import { stampWindowsVersion, verifyWindowsVersion } from "./windows-version";

async function main() {
  assert.equal(process.platform, "win32", "Windows native executable only");
  const root = path.resolve(__dirname, "..");
  const version = await readProductVersion(root);
  assert.deepEqual(
    JSON.parse(
      await fs.readFile(path.join(root, "dist-native/build.json"), "utf8"),
    ),
    version,
    "Rebuild the native frontend with the same version and channel first",
  );
  const args = process.argv.slice(2);
  const fast = args.length === 1 && args[0] === "--local-fast";
  assert.ok(fast || !args.length, "Unexpected stamp arguments");
  if (fast) assert.equal(version.channel, "development");
  const file = nativeExecutable(root, fast ? "local-fast" : "release");
  const original = await fs.readFile(file);
  try {
    verifyWindowsVersion(original, version);
  } catch {
    await fs.writeFile(file, stampWindowsVersion(original, version));
    verifyWindowsVersion(await fs.readFile(file), version);
  }
  console.log(
    `Native executable version: ${version.version} (${version.channel})`,
  );
}

main().catch((error: unknown) => {
  console.error(error);
  process.exitCode = 1;
});
