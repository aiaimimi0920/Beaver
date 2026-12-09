import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { EvidenceViewer } from "../src/ui/validation/EvidenceViewer";
import type { ValidationRun } from "../src/ui/validation/types";

test("collapsed evidence details do not serialize the recorded state", () => {
  const priorWindow = Object.getOwnPropertyDescriptor(globalThis, "window");
  let serializations = 0;
  const events = Array.from({ length: 500 }, (_, index) => ({
    step: "synthetic-step-" + index,
    time: index / 60,
    action: { kind: "wait", frames: 1 },
  }));
  const evidence = {
    id: "recording",
    file: "recording.webm",
    sha256: "a".repeat(64),
    kind: "video",
    point: "recording",
    start: 0,
    end: 10,
    references: [],
    state: {
      toJSON() {
        serializations++;
        return { duration: 10, events };
      },
    },
  };
  const run: ValidationRun = {
    id: "run",
    projectId: "project",
    snapshotId: "frozen-snapshot",
    kind: "visual",
    status: "completed",
    phase: "completed",
    verdict: "needsReview",
    managed: true,
    taskId: null,
    releaseId: null,
    createdAt: "2026-01-01",
    finishedAt: "2026-01-01",
    flow: null,
    baselineId: null,
    runnerVersion: "fixture",
    engineVersion: "fixture",
    completedSteps: events.length,
    error: null,
    log: "",
    evidence: [evidence],
    code: null,
    judgments: [],
    confirmations: [],
  };
  try {
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: { __TAURI__: {} },
    });
    const markup = renderToStaticMarkup(
      createElement(EvidenceViewer, {
        run,
        selection: { evidenceId: evidence.id },
        change: () => assert.fail("display must not change evidence selection"),
      }),
    );
    assert.match(
      markup,
      /<details><summary>本画面的状态与事件<\/summary><\/details>/,
    );
    assert.match(markup, /<video.*preload="metadata"/);
    assert.match(markup, /设为反馈起点/);
    assert.doesNotMatch(markup, /synthetic-step-/);
    assert.equal(serializations, 0);
  } finally {
    if (priorWindow) Object.defineProperty(globalThis, "window", priorWindow);
    else Reflect.deleteProperty(globalThis, "window");
  }
});
