import { strict as assert } from "node:assert";
import { test } from "node:test";
import type { DeliveryWorkflow } from "../src/shared/asset-delivery";
import type { AssetStage } from "../src/shared/asset-task";
import type { TaskStatus } from "../src/shared/types";
import {
  productionPhaseLabel,
  stageDeliveryPresentation,
} from "../src/ui/asset-task/asset-delivery-presentation";

const composeStage = (id: string, name: string): AssetStage => ({
  id,
  name,
  status: "pending",
  dependencies: [],
  objects: [],
  evidence: "",
  round: 1,
});
const setup = composeStage("brief", "资料准备");
const scene = composeStage("scene", "场景搭建");
const stages = [setup, scene];
const workflow: DeliveryWorkflow = {
  templateId: "staged-plan",
  templateVersion: 2,
  approved: ["brief-v1"],
  pending: null,
  history: ["brief-v1"],
};
const view = (
  status: TaskStatus,
  expected: DeliveryWorkflow = workflow,
  value: DeliveryWorkflow = expected,
  receivedRevision = 12,
) =>
  stageDeliveryPresentation(
    { revision: 12, delivery: expected, stages },
    { revision: receivedRevision, workflow: value },
    status,
  );

test("stage approval is not the same as final merge or its failure", () => {
  const approved = {
    ...workflow,
    approved: ["brief-v1", "scene-v1"],
    history: ["brief-v1", "scene-v1"],
  };
  for (const [status, result] of [
    ["completed", "任务已合入"],
    ["conflict", "任务合入有冲突"],
    ["failed", "任务未完成"],
    ["interrupted", "任务已中断，可继续"],
  ] as const) {
    assert.deepEqual(view(status, approved), {
      current: true,
      stage: undefined,
      label: "所有阶段已批准，" + result,
    });
    assert.equal(
      productionPhaseLabel("ready", status),
      "制作已核验 · " + result,
    );
  }
  assert.equal(
    view("running", approved).label,
    "所有阶段已批准，等待任务完成检查与合入",
  );
  assert.equal(
    productionPhaseLabel("ready", "queued"),
    "制作已核验 · 等待任务检查与合入",
  );
});

test("rolled-back delivery and progress report history, even at the exact revision", () => {
  const approved = { ...workflow, approved: ["brief-v1", "scene-v1"] };
  assert.deepEqual(view("rolledBack", approved), {
    current: false,
    label: "任务已回退；以下保留历史候选和审批记录。",
  });
  for (const phase of ["ready", "producing"]) {
    assert.equal(
      productionPhaseLabel(phase, "rolledBack"),
      "任务已回退 · 历史制作记录",
    );
  }
});

test("shows the exact live stage and distinguishes a ready submitted candidate", () => {
  const pending = { ...workflow, pending: "scene-v1" };
  assert.deepEqual(view("awaitingInput", pending), {
    current: true,
    stage: scene,
    label: "等待批准候选文件",
  });
  assert.deepEqual(view("running"), {
    current: true,
    stage: scene,
    label: "当前阶段：场景搭建",
  });
  assert.equal(view("running", { ...workflow, approved: [] }).stage, setup);
  assert.equal(productionPhaseLabel("producing", "running"), "制作中");
  assert.equal(productionPhaseLabel("adjusting", "running"), "调整中");
});

test("future/older reads and replayed workflows do not supply a current count or stage", () => {
  for (const receivedRevision of [11, 13]) {
    assert.deepEqual(view("running", workflow, workflow, receivedRevision), {
      current: false,
      label: "正在同步当前阶段交付；以下候选仅供历史浏览。",
    });
  }
  for (const replay of [
    { ...workflow, templateId: "other-template" },
    { ...workflow, templateVersion: 1 },
    { ...workflow, approved: ["different-brief"] },
    { ...workflow, pending: "other-candidate" },
  ]) {
    assert.deepEqual(view("running", workflow, replay), {
      current: false,
      label: "交付记录与当前阶段不一致；以下候选仅供历史浏览。",
    });
  }
});

test("a matching malformed flow cannot falsely say all stages are approved", () => {
  for (const state of [
    { ...workflow, approved: ["brief-v1", "brief-v1"] },
    { ...workflow, approved: ["brief-v1", "scene-v1", "extra"] },
    { ...workflow, approved: ["brief-v1", "scene-v1"], pending: "extra" },
    { ...workflow, pending: "brief-v1" },
  ]) {
    assert.equal(view("running", state).current, false);
  }
  assert.deepEqual(
    stageDeliveryPresentation(
      { revision: 12, delivery: workflow, stages },
      { revision: 12, workflow: null },
      "running",
    ),
    {
      current: false,
      label: "交付记录与当前阶段不一致；以下候选仅供历史浏览。",
    },
  );
});
