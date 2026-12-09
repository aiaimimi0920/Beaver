import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { FrameworkState } from "../src/shared/framework";
import { FrameworkEvidence } from "../src/ui/asset-task/FrameworkEvidence";

test("closed evidence still lists exact activity and counts without serializing hidden payloads", () => {
  const formatted: string[] = [];
  const probe = (type: string) => ({
    toJSON() {
      formatted.push(type);
      return { type, text: "durable payload" };
    },
  });
  const data: FrameworkState = {
    configuration: {
      revision: 2,
      rules: [],
      plugins: [],
      semanticRequired: false,
    },
    operations: [
      {
        id: "running-exact",
        requestId: "r1",
        taskId: "fixture",
        job: { kind: "check", candidateId: "some-candidate" },
        status: "running",
        source: "owner",
        createdAt: "2026-01-01T00:00:00Z",
        result: probe("operation"),
      },
      {
        id: "cancelled-exact",
        requestId: "r2",
        taskId: "fixture",
        job: { kind: "inputExport", attemptId: "attempt-1" },
        status: "cancelled",
        source: "owner",
        createdAt: "2026-01-01T00:00:00Z",
        error: "actual cancellation",
        result: probe("other operation"),
      },
    ],
    traces: [probe("trace 1"), probe("trace 2")],
    checks: [probe("check")],
    judgments: [],
    observations: [probe("observation")],
    recovery: [probe("recovery")],
    currentRecovery: probe("current recovery"),
    coverage: { tools: "synthetic metadata" },
  };
  let commands = 0;
  const html = renderToStaticMarkup(
    createElement(FrameworkEvidence, {
      data,
      busy: false,
      action: async () => {
        commands += 1;
      },
    }),
  );
  for (const summary of [
    "check · running · running-exact",
    "inputExport · cancelled · cancelled-exact",
    "实际观察到的工具事件 · 2",
    "候选技术检查 · 1",
    "视觉评价与来源 · 0",
    "实时观察帧身份 · 1",
    "恢复历史 · 1",
    "当前恢复与证据范围",
  ])
    assert.ok(html.includes("<summary>" + summary + "</summary>"), summary);
  assert.doesNotMatch(html, /<pre|<details open|durable payload/);
  assert.deepEqual(formatted, []);
  assert.equal(commands, 0);
});
