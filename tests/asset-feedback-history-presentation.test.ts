import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { AssetFeedback, AssetTaskState } from "../src/shared/asset-task";
import { FeedbackHistory } from "../src/ui/asset-task/FeedbackHistory";

const time = "2021-01-02T00:00:00Z";
const asset: AssetTaskState = {
  taskId: "asset",
  projectId: "fixture",
  protocolVersion: 1,
  revision: 2,
  round: 1,
  phase: "making",
  stages: [],
  sessionId: null,
  checkpoint: null,
  lastFrame: null,
  recovery: null,
  feedback: [],
};
const feedback = (patch: Partial<AssetFeedback>): AssetFeedback => ({
  sourceTaskId: asset.taskId,
  taskId: asset.taskId,
  id: "feedback",
  timing: "now",
  text: "本次修改记录",
  status: "received",
  annotations: [],
  round: 1,
  createdAt: time,
  deliveredAt: null,
  impact: "",
  affectedStages: [],
  resumeStages: [],
  imageObservation: "",
  evidence: "",
  checkpoint: null,
  history: [],
  reference: {
    taskId: asset.taskId,
    projectId: asset.projectId,
    id: "reference",
    frame: {
      id: "frame",
      sessionId: "observer",
      generation: "generation",
      sceneRevision: 3,
      viewRevision: 6,
      capturedAt: Date.parse(time),
      width: 32,
      height: 16,
      viewMatrix: [],
      projectionMatrix: [],
    },
    pick: null,
    sha256: "a".repeat(64),
    used: true,
  },
  ...patch,
});
const panel = (rows: AssetFeedback[]) =>
  renderToStaticMarkup(
    createElement(FeedbackHistory, {
      id: asset.taskId,
      asset: { ...asset, feedback: rows },
      run: async () => {
        throw new Error("Rendering must not dispatch an operation");
      },
    }),
  );

test("feedback history retains newest-first order and scope without mutating its input", () => {
  const oldest = feedback({
    id: "forwarded",
    taskId: "follow-up",
    status: "forwarded",
    text: "原修改说明",
  });
  const newest = feedback({
    id: "newest",
    text: "未处理的修改说明",
    round: 2,
    timing: "afterRound",
  });
  const rows = [oldest, newest];
  Object.freeze(rows);
  const html = panel(rows);
  assert.ok(html.indexOf(newest.text) < html.indexOf(oldest.text));
  assert.match(html, /处理记录 · 2 条/);
  assert.match(html, /归入后续任务 follow-up/);
  assert.match(html, /等待当前制作轮次完成与检查/);
  assert.equal((html.match(/>撤回<\/button>/g) ?? []).length, 1);
  assert.equal((html.match(/aria-expanded="false"/g) ?? []).length, 2);
  assert.doesNotMatch(html, /反馈编号/);
});

test("empty history still explains what the creator has not submitted", () => {
  const html = panel([]);
  assert.match(html, /处理记录 · 0 条/);
  assert.match(html, /尚未提交修改要求/);
  assert.doesNotMatch(html, /<button/);
});
