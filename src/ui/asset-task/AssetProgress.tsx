import { useRef, useState } from "react";
import type { AssetStage, AssetTaskState } from "../../shared/asset-task";
import type { TaskStatus } from "../../shared/types";
import { productionPhaseLabel } from "./asset-delivery-presentation";

const stageNames: Record<string, string> = {
  pending: "待开始",
  running: "进行中",
  completed: "已完成",
  suspended: "暂挂",
  deciding: "等待决策",
  adjusting: "需调整",
  checking: "需复核",
  failed: "失败",
};

const openStageStatuses = new Set([
  "running",
  "suspended",
  "deciding",
  "adjusting",
  "checking",
  "failed",
]);

function AssetStageProgress({
  stage,
  names,
}: {
  stage: AssetStage;
  names: ReadonlyMap<string, string>;
}) {
  const [chosenOpen, chooseOpen] = useState<boolean | null>(null);
  const nativeClick = useRef<boolean | null>(null);
  return (
    <li data-status={stage.status}>
      <details
        open={chosenOpen ?? openStageStatuses.has(stage.status)}
        onToggle={(event) => {
          if (
            event.target !== event.currentTarget ||
            nativeClick.current === null
          )
            return;
          const open = nativeClick.current;
          nativeClick.current = null;
          chooseOpen(open);
        }}
      >
        <summary
          onClick={(event) => {
            // Let the browser perform the toggle, including keyboard and
            // assistive activation. A status-driven toggle is not user input.
            if (event.defaultPrevented || event.button !== 0) return;
            const details = event.currentTarget.parentElement;
            if (details instanceof HTMLDetailsElement)
              nativeClick.current = !details.open;
          }}
        >
          <strong>{stage.name}</strong>
          <span>{stageNames[stage.status] ?? stage.status}</span>
        </summary>
        <p className="asset-caption">
          第 {stage.round} 轮 · {stage.id}
        </p>
        {stage.dependencies.length > 0 && (
          <p>
            依赖：
            {stage.dependencies.map((id) => names.get(id) ?? id).join("、")}
          </p>
        )}
        {stage.objects.length > 0 && (
          <p>关联对象：{stage.objects.join("、")}</p>
        )}
        {stage.evidence && (
          <p className="asset-evidence">结果依据：{stage.evidence}</p>
        )}
      </details>
    </li>
  );
}

export function AssetProgress({
  asset,
  status,
}: {
  asset: AssetTaskState;
  status: TaskStatus;
}) {
  const names = new Map(asset.stages.map((stage) => [stage.id, stage.name]));
  return (
    <section className="asset-progress" aria-label="实际制作阶段">
      <header>
        <strong>
          第 {asset.round} 轮 · {productionPhaseLabel(asset.phase, status)}
        </strong>
        <span>
          {asset.stages.filter((stage) => stage.status === "completed").length}{" "}
          / {asset.stages.length} 阶段完成
        </span>
      </header>
      {asset.recovery && (
        <p className="asset-notice">恢复说明：{asset.recovery}</p>
      )}
      {!asset.stages.length && (
        <p className="asset-caption">等待 AI 报告实际制作阶段与依赖。</p>
      )}
      <ol className="asset-stage-list">
        {asset.stages.map((stage) => (
          <AssetStageProgress
            key={JSON.stringify([
              asset.projectId,
              asset.taskId,
              stage.round,
              stage.id,
            ])}
            stage={stage}
            names={names}
          />
        ))}
      </ol>
      {asset.checkpoint && (
        <details>
          <summary>最近保存点</summary>
          <p className="asset-caption">{asset.checkpoint}</p>
          <p className="asset-caption">
            恢复仅覆盖已保存场景；相对修改需要先核验。
          </p>
        </details>
      )}
    </section>
  );
}
