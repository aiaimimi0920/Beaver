import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ReleaseStatus } from "../src/ui/validation/ReleaseStatus";
import { type ReleaseCheck, verdictLabel } from "../src/ui/validation/types";

test("fresh integrity errors replace the historical pass label in release review", () => {
  const error = "GUT 报告证据已缺失或更改：gut.log";
  const check: ReleaseCheck = {
    id: "release-fixture",
    projectId: "draft",
    snapshotId: "snapshot-fixture",
    scopeId: "candidate-fixture",
    preset: "Windows Desktop",
    visualRequired: true,
    policyVersion: "fixture",
    runIds: ["code", "visual"],
    createdAt: "2026-12-10T02:00:00Z",
    ready: false,
    integrityError: error,
    missing: [],
    excluded: [],
    items: [
      {
        runId: "code",
        kind: "code",
        flowId: null,
        status: "completed",
        phase: "completed",
        verdict: "autoPassed",
        passed: false,
        integrityError: error,
      },
      {
        runId: "visual",
        kind: "visual",
        flowId: "level",
        status: "completed",
        phase: "completed",
        verdict: "userPassed",
        passed: true,
      },
    ],
  };
  const html = renderToStaticMarkup(
    createElement(ReleaseStatus, { check, openRun: () => undefined }),
  );
  assert.match(html, /已完成 · 证据未通过核验/);
  assert.doesNotMatch(html, /代码验收通过/);
  assert.match(html, /gut\.log/);
  assert.match(html, /已完成 · 用户已认可/);
});

test("only an explicit integrity exception changes the stored verdict text", () => {
  assert.equal(
    verdictLabel({
      kind: "visual",
      verdict: "autoPassed",
      integrityError: "missing artifact",
    }),
    "证据未通过核验",
  );
  assert.equal(
    verdictLabel({ kind: "visual", verdict: "autoPassed" }),
    "自动对比通过",
  );
  assert.equal(
    verdictLabel({ kind: "code", verdict: "autoPassed" }),
    "代码验收通过",
  );
  assert.equal(verdictLabel({ kind: "code", verdict: "pending" }), "待判断");
});
