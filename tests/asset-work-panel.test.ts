import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { AssetWork, WorkAttempt } from "../src/shared/asset-work";
import { WorkPanel } from "../src/ui/asset-task/WorkPanel";

const definition = {
  title: "场景搭建",
  goal: "完成场景分镜",
  acceptance: "相机与模型均可查看",
};
const subtask: AssetWork["subtasks"][number] = {
  id: "task-render",
  stageId: "layout",
  definition,
  status: "completed",
  lastAttemptId: "attempt-1",
  note: "备注仅在展开时可见",
};

test("a folded stage list leaves all heavy report bodies unformatted and only renders existing summaries", () => {
  let serializations = 0;
  const attempt: WorkAttempt = {
    id: "attempt-1",
    subtaskId: subtask.id,
    stageId: "layout",
    definition,
    status: "completed",
    threadId: "frozen-thread",
    turnId: "frozen-turn",
    sessionId: null,
    checkpoint: "input",
    endCheckpoint: "output",
    assetRevision: 1,
    inputCandidates: [],
    inputFiles: [
      { role: "source", path: "fixed/foo.glb", sha256: "a".repeat(64) },
    ],
    inputs: {
      toJSON() {
        serializations++;
        return { body: "未打开的报告" };
      },
    },
    outputs: {},
    tools: [],
    summary: "冻结历史",
    recoveryNote: "",
    startedAt: "2026-12-09T00:12:00Z",
    endedAt: null,
  };
  const pending = {
    ...subtask,
    id: "task-color",
    stageId: "paint",
    definition: { ...definition, title: "色彩检查" },
    status: "pending" as const,
  };
  const markup = renderToStaticMarkup(
    createElement(WorkPanel, {
      work: { subtasks: [subtask, pending], attempts: [attempt] },
      currentStage: "layout",
    }),
  );
  assert.match(markup, /场景搭建 · 已报告完成 · layout（当前阶段）/);
  assert.match(markup, /色彩检查 · 待执行 · paint/);
  assert.ok(markup.indexOf("场景搭建") < markup.indexOf("色彩检查"));
  assert.equal((markup.match(/<summary>/g) ?? []).length, 2);
  assert.doesNotMatch(markup, /<pre|fixed\/foo\.glb|冻结历史|frozen-thread/);
  assert.equal(serializations, 0);
});

test("stage delivery remains explicit about an empty work history", () => {
  for (const work of [undefined, { subtasks: [], attempts: [] }]) {
    const markup = renderToStaticMarkup(createElement(WorkPanel, { work }));
    assert.match(markup, /尚未登记子任务/);
    assert.doesNotMatch(markup, /<details|<pre/);
  }
});
