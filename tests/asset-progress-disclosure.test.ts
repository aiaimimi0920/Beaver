import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { AssetStage, AssetTaskState } from "../src/shared/asset-task";
import { AssetProgress } from "../src/ui/asset-task/AssetProgress";

const stage = (
  id: string,
  status: string,
  annotations: Partial<AssetStage> = {},
): AssetStage => ({
  id,
  status,
  name: "阶段 " + id,
  dependencies: [],
  objects: [],
  evidence: "",
  round: 1,
  ...annotations,
});

const state: AssetTaskState = {
  checkpoint: "模拟保留点",
  taskId: "asset",
  projectId: "project",
  protocolVersion: 1,
  revision: 4,
  round: 1,
  sessionId: null,
  phase: "running",
  stages: [
    stage("design", "running"),
    stage("paint", "pending", {
      dependencies: ["design", "unknown-id"],
      objects: ["mesh:arm"],
      evidence: "精确可见的结果",
    }),
    stage("blocked", "suspended"),
    stage("done", "completed"),
  ],
  feedback: [],
  lastFrame: null,
  recovery: null,
};

test("unvisited stages retain the previous active/completed default and native disclosure", () => {
  const html = renderToStaticMarkup(
    createElement(AssetProgress, { asset: state, status: "running" }),
  );
  assert.match(html, /data-status="running"><details open=""><summary>/);
  assert.match(html, /data-status="suspended"><details open=""><summary>/);
  assert.match(html, /data-status="pending"><details><summary>/);
  assert.match(html, /data-status="completed"><details><summary>/);
});

test("collapsed details preserve the full evidence, ordered dependency fallback and native checkpoint without extra action", () => {
  const html = renderToStaticMarkup(
    createElement(AssetProgress, { asset: state, status: "running" }),
  );
  assert.match(html, /依赖：阶段 design、unknown-id/);
  assert.match(html, /关联对象：mesh:arm/);
  assert.match(html, /结果依据：精确可见的结果/);
  assert.match(html, /<details><summary>最近保存点<\/summary>/);
  assert.doesNotMatch(html, /<button|role="button"/);
});
