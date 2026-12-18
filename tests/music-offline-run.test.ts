import assert from "node:assert/strict";
import test from "node:test";
import { traceFailure } from "../scripts/lib/music-offline-run";

const finished = { status: 0, stdout: "", stderr: "", signal: null };
const timeout = Object.assign(new Error("docker.exe"), { code: "ETIMEDOUT" });

test("离线内层超时保留已进入游戏的证据，不记为回传或重放成功", () => {
  const failure = traceFailure(
    {
      ...finished,
      stdout: "ISOLATED Linux wine-10\nGodot Engine v4.5.1\n",
      stderr: "TRACE_START 180\nTRACE_EXIT 124\n",
      status: 124,
    },
    finished,
  );
  assert.equal(failure.clientError, null);
  assert.equal(failure.traceExit, 124);
  assert(failure.traceStarted && failure.godotStarted);
  assert(
    !failure.gameReceiptSeen && !failure.threadsStarted && !failure.endSeen,
  );
  assert.equal(failure.containerAtCheck, "not-listed");
});

test("客户端超时与容器退出分开；游戏回执不能替代缺失的跟踪尾部", () => {
  const run = {
    ...finished,
    status: null,
    error: timeout,
    stdout: "BEAVER_MUSIC_OK {}\nTHREAD 15\n" + "read()\n".repeat(2000),
    stderr: "TRACE_START 300\nTRACE_EXIT 0\n",
  };
  const failure = traceFailure(run, { ...finished, stdout: "running\n" });
  assert.equal(failure.clientError, "ETIMEDOUT");
  assert.equal(failure.clientExit, null);
  assert.equal(failure.traceExit, 0);
  assert.equal(failure.containerAtCheck, "running");
  assert(failure.gameReceiptSeen && failure.threadsStarted && !failure.endSeen);
  assert.equal(failure.receivedBytes, Buffer.byteLength(run.stdout));
  assert.equal(failure.header, "BEAVER_MUSIC_OK {}");
});

test("未启动跟踪且复查失败时不推断已退出，错误摘录有上限", () => {
  const failure = traceFailure(
    { ...finished, status: 125, stderr: "docker: " + "x".repeat(8192) },
    { ...finished, error: timeout, status: null },
  );
  assert.equal(failure.traceExit, null);
  assert(!failure.traceStarted && !failure.godotStarted && !failure.endSeen);
  assert.equal(failure.containerAtCheck, "unknown");
  assert.equal(failure.stderr.length, 2048);
});
