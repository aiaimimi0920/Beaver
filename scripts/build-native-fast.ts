import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readProductVersion } from "./product-version";

async function main() {
  assert.equal(process.platform, "win32");
  assert.equal((await readProductVersion()).channel, "development");
  const npm = process.env.npm_execpath;
  assert.ok(npm, "Use npm run build:native:fast");
  const options = { stdio: "inherit", windowsHide: true } as const;
  execFileSync(process.execPath, [npm, "run", "build:native:inputs"], options);
  execFileSync(
    "cargo",
    ["build", "--profile", "local-fast", "--locked", "-p", "beaver-desktop"],
    options,
  );
  execFileSync(
    process.execPath,
    ["--import", "tsx", "scripts/stamp-native-version.ts", "--local-fast"],
    options,
  );
  console.log("local-fast: development only; not a release candidate");
}

void main();
