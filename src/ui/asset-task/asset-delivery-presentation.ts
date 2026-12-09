import type { DeliveryState } from "../../shared/asset-delivery";
import type { AssetStage, AssetTaskState } from "../../shared/asset-task";
import type { TaskStatus } from "../../shared/types";

const terminal: Partial<Record<TaskStatus, string>> = {
  completed: "任务已合入",
  conflict: "任务合入有冲突",
  failed: "任务未完成",
  interrupted: "任务已中断，可继续",
  rolledBack: "任务已回退",
};
const phaseNames: Record<string, string> = {
  producing: "制作中",
  adjusting: "调整中",
};

export function productionPhaseLabel(phase: string, status: TaskStatus) {
  if (status === "rolledBack") return "任务已回退 · 历史制作记录";
  if (phase !== "ready") return phaseNames[phase] ?? phase;
  return `制作已核验 · ${terminal[status] ?? "等待任务检查与合入"}`;
}

type DeliveryPresentation = {
  current: boolean;
  stage?: AssetStage;
  label: string;
};

export function stageDeliveryPresentation(
  asset: Pick<AssetTaskState, "revision" | "delivery" | "stages">,
  data: Pick<DeliveryState, "revision" | "workflow">,
  status: TaskStatus,
): DeliveryPresentation {
  if (status === "rolledBack")
    return {
      current: false,
      label: "任务已回退；以下保留历史候选和审批记录。",
    };
  if (data.revision !== asset.revision)
    return {
      current: false,
      label: "正在同步当前阶段交付；以下候选仅供历史浏览。",
    };

  const workflow = data.workflow;
  const expected = asset.delivery;
  if (
    !workflow ||
    !expected ||
    workflow.templateId !== expected.templateId ||
    workflow.templateVersion !== expected.templateVersion ||
    workflow.pending !== expected.pending ||
    !Array.isArray(workflow.approved) ||
    !Array.isArray(expected.approved) ||
    workflow.approved.length !== expected.approved.length ||
    !asset.stages.length ||
    workflow.approved.length > asset.stages.length ||
    workflow.approved.some(
      (id, index) => !id || id !== expected.approved[index],
    ) ||
    new Set(workflow.approved).size !== workflow.approved.length ||
    (workflow.pending !== null &&
      (!workflow.pending ||
        workflow.approved.length === asset.stages.length ||
        workflow.approved.includes(workflow.pending)))
  )
    return {
      current: false,
      label: "交付记录与当前阶段不一致；以下候选仅供历史浏览。",
    };

  const stage = asset.stages[workflow.approved.length];
  return {
    current: true,
    stage,
    label: workflow.pending
      ? "等待批准候选文件"
      : stage
        ? `当前阶段：${stage.name}`
        : `所有阶段已批准，${terminal[status] ?? "等待任务完成检查与合入"}`,
  };
}
