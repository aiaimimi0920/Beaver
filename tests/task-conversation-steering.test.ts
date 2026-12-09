import test from "node:test";
import assert from "node:assert/strict";
import { submitContinuation } from "../src/shared/task-conversation";
import { dispatchLegacyCall } from "../src/main/legacy-task-steering";

test("the conversation sends only its displayed intent and clears the draft only on acceptance", async () => {
  for (const status of [
    "running",
    "queued",
    "interrupted",
    "failed",
  ] as const) {
    let draft = "correct the proportions";
    let calls = 0;
    await submitContinuation(
      { id: "t", status },
      draft,
      async (method, input) => {
        calls++;
        assert.equal(method, "task.continue");
        assert.deepEqual(
          input,
          status === "running"
            ? { id: "t", text: draft, steerOnly: true }
            : { id: "t", text: draft },
        );
        assert.notEqual(draft, "");
      },
      () => {
        draft = "";
      },
    );
    assert.equal(calls, 1);
    assert.equal(draft, "");
  }
});

test("a stale running conversation never retries and the player keeps their text", async () => {
  let draft = "retain this draft";
  let calls = 0;
  await assert.rejects(
    submitContinuation(
      { id: "t", status: "running" },
      draft,
      async () => {
        calls++;
        throw Error("not running");
      },
      () => {
        draft = "";
      },
    ),
    /not running/,
  );
  assert.equal(calls, 1);
  assert.equal(draft, "retain this draft");
});

test("legacy Electron never invokes its resume-capable API for a strict or malformed live intent", async () => {
  const calls: unknown[] = [];
  const api = {
    async call(method: string, input: unknown) {
      calls.push([method, input]);
      return "accepted";
    },
  };
  for (const value of [true, "true", null]) {
    await assert.rejects(
      dispatchLegacyCall(api, "task.continue", {
        id: "t",
        text: "late",
        steerOnly: value,
      }),
      /旧版 Electron/,
    );
  }
  assert.deepEqual(calls, []);
  const stopped = { id: "t", text: "continue" };
  const ordinary = { id: "t", text: "continue", steerOnly: false };
  assert.equal(
    await dispatchLegacyCall(api, "task.continue", stopped),
    "accepted",
  );
  assert.equal(
    await dispatchLegacyCall(api, "task.continue", ordinary),
    "accepted",
  );
  assert.deepEqual(calls, [
    ["task.continue", stopped],
    ["task.continue", ordinary],
  ]);
});
