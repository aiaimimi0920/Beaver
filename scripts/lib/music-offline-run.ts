import assert from "node:assert/strict";
import { spawnSync, type SpawnSyncReturns } from "node:child_process";
import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

// Never send the game or run instructions to a configured remote context.
function docker(args: string[], timeout: number, input?: string) {
  return spawnSync(
    "docker.exe",
    ["--host", "npipe:////./pipe/dockerDesktopLinuxEngine", ...args],
    {
      input,
      encoding: "utf8",
      windowsHide: true,
      maxBuffer: 64 << 20,
      timeout,
    },
  );
}

function output(result: SpawnSyncReturns<string>) {
  if (result.stderr) console.error(result.stderr);
  if (result.error) throw result.error;
  assert.equal(
    result.status,
    0,
    "离线宿主检查失败：" + result.stdout.slice(0, 2048),
  );
  return result.stdout;
}

// A killed Docker client does not imply the container has exited. Report
// only what we observed about this attempt, never stop a sibling's run.
type Observation = Pick<
  SpawnSyncReturns<string>,
  "stdout" | "stderr" | "error" | "status" | "signal"
>;

export function traceFailure(run: Observation, query: Observation) {
  const stdout = run.stdout ?? "";
  const stderr = run.stderr ?? "";
  const exit = stderr.match(/^TRACE_EXIT (\d+)$/m)?.[1];
  const state =
    query.error || query.status !== 0
      ? "unknown"
      : query.stdout.trim() || "not-listed";
  return {
    clientError: (run.error as NodeJS.ErrnoException | undefined)?.code ?? null,
    clientExit: run.status,
    signal: run.signal,
    containerAtCheck: state,
    traceStarted: /^TRACE_START \d+$/m.test(stderr),
    traceExit: exit === undefined ? null : Number(exit),
    godotStarted: /^Godot Engine /m.test(stdout),
    gameReceiptSeen: /^BEAVER_MUSIC_OK /m.test(stdout),
    threadsStarted: /^THREAD \d+$/m.test(stdout),
    endSeen: stdout.endsWith("\nEND_TRACE\n"),
    receivedBytes: Buffer.byteLength(stdout),
    // Keep a bounded boot/error excerpt, never dump partial syscall logs
    // as access.log or pass an incomplete run to the acceptance verifier.
    header: stdout.slice(0, 4096).split("\nTHREAD ", 1)[0],
    stderr: stderr.slice(0, 2048),
  };
}

export function offlineImage(image: string) {
  const id = output(
    docker(["image", "inspect", "--format", "{{.Id}}", image], 125000),
  ).trim();
  assert(/^sha256:[0-9a-f]{64}$/.test(id));
  return id;
}

export function runOffline(
  { game, run }: { game: string; run: string },
  id: string,
  seconds: 180 | 300,
) {
  const script = fs
    .readFileSync("tests/music-godot/offline/trace.sh", "utf8")
    .replaceAll("\r\n", "\n");
  const label = "beaver.music.trace=" + randomUUID();
  const result = docker(
    [
      "run",
      "--rm",
      "-i",
      "--label=" + label,
      "--network=none",
      "--pull=never",
      "--read-only",
      "--cap-drop=ALL",
      "--security-opt=no-new-privileges",
      "--pids-limit=256",
      "--memory=3g",
      "--user=10001:10001",
      "--tmpfs=/tmp:rw,exec,nosuid,nodev,size=1600m",
      "--mount",
      "type=bind,source=" + game + ",target=/game,readonly",
      id,
      "/bin/sh",
      "-s",
      "--",
      String(seconds),
    ],
    (seconds + 35) * 1000,
    script,
  );
  if (result.error || result.status !== 0) {
    const query = docker(
      ["ps", "--all", "--filter", "label=" + label, "--format", "{{.State}}"],
      15000,
    );
    const failure = {
      image: id,
      label,
      seconds,
      ...traceFailure(result, query),
    };
    fs.writeFileSync(
      path.join(run, "offline-failure.json"),
      JSON.stringify(failure, null, 2),
      { flag: "wx" },
    );
  }
  return output(result);
}
