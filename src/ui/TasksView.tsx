import { useEffect, useMemo, useState } from "react";
import type { Task, Reference } from "../shared/types";
import { directions, type TaskDirection } from "../shared/task-board";
import { call, type Run } from "./api";
import { TaskBoard } from "./TaskBoard";
import { TaskBoardBrowse } from "./task-board-browse";
import { TaskConversation } from "./TaskConversation";
import { Field } from "./components";
import { PagedEditor } from "./PagedEditor";
import { ObjectTasksPanel } from "./object-tasks/ObjectTasksPanel";
import {
  applyTaskCreationPreset,
  taskExecutionForMode,
  type TaskCreationMode,
  type TaskCreationPreset,
} from "./task-creation-mode";

const presets: readonly (TaskCreationPreset & {
  label: string;
  direction: TaskDirection;
})[] = [
  {
    label: "原创对话游戏",
    direction: "story",
    text: "基于当前项目扩展原创角色、对话和玩法，不复制参考作品的剧情或素材。自行选择上下文，接入 Godot 并验证。具体目标：",
  },
  {
    label: "参考生成图片",
    direction: "visual",
    text: "根据附带参考与反馈生成游戏图片，保留原素材，保持风格并接入游戏。不使用占位内容冒充成功；服务不可用时如实报告。需要生成：",
  },
  {
    label: "统一素材风格",
    direction: "visual",
    text: "检查附带素材，统一色板、线条、光照和比例，保留指定内容并验证游戏引用。需要保留或调整：",
  },
  {
    label: "生成或优化音频",
    direction: "audio",
    text: "根据参考与试听反馈生成或优化音频，处理循环、响度与游戏引用，保留原文件。服务不可用时如实报告。要求：",
  },
  {
    label: "独立审查",
    direction: "review",
    readOnly: true,
    text: "只审查项目，不修改文件。报告运行错误、存读档、素材引用和缺失测试，注明位置、复现步骤与验证结果。",
  },
  {
    label: "准备游戏导出",
    direction: "release",
    text: "准备当前桌面系统的可运行导出预设，检查 Godot 及匹配导出模板，不覆盖已有设置，验证交付资源并如实报告。",
  },
  {
    label: "创作程序化配乐",
    direction: "audio",
    nativeMusic: true,
    text: "创作八小节原创 .bmus v2 乐谱，使用 beaver_music_score 创建并校验，保留已有作品。只用数学合成，不调用外部音乐服务，不生成音频文件。设计主题、乐器与 performance 乐段、探索和紧张编曲及交互音效。用 performance.bindings 定义进入危险、返回安全的换段规则和独立的连续强度控制。用 beaver_music_check 检查并复核告警，交付可在 Beaver 实演的乐谱。风格与要求：",
  },
];

export function TasksView({
  projectId,
  tasks,
  refs,
  clearRefs,
  run,
  initialTaskId = "",
  openValidation,
}: {
  projectId: string;
  tasks: Task[];
  refs: Reference[];
  clearRefs: () => void;
  run: Run;
  initialTaskId?: string;
  openValidation?: (taskId: string) => void;
}) {
  const [selected, setSelected] = useState(initialTaskId);
  const boardBrowse = useMemo(() => new TaskBoardBrowse(), [projectId]);
  const [taskSource, setTaskSource] = useState<"legacy" | "object">("legacy");
  const [composing, setComposing] = useState(false);
  const [dismissedRefs, setDismissedRefs] = useState(false);
  useEffect(() => setDismissedRefs(false), [refs]);
  const [prompt, setPrompt] = useState("");
  const [direction, setDirection] = useState<TaskDirection>("general");
  const [limits, setLimits] = useState("");
  const [minutes, setMinutes] = useState(0);
  const [mode, setMode] = useState<TaskCreationMode>("code");
  const review = mode === "review";
  const assetTask = mode === "asset";
  const [decompose, setDecompose] = useState(true);
  const [autoAccept, setAutoAccept] = useState(true);
  const [askRatio, setAskRatio] = useState<AskRatio | null>(null);
  const [busy, setBusy] = useState(false);
  const task = tasks.find((t) => t.id === selected);
  if (task) {
    const conversation = (
      <div className="task-validation-conversation">
        {openValidation && (
          <div className="task-validation-link">
            <button onClick={() => openValidation(task.id)}>
              查看代码验收与画面
            </button>
          </div>
        )}
        <TaskConversation
          key={task.id}
          task={task}
          tasks={tasks}
          run={run}
          back={() => {
            boardBrowse.returned();
            setSelected("");
          }}
          open={setSelected}
        />
      </div>
    );
    return task.assetTask && "__TAURI__" in window ? (
      <div className="asset-task-detail">
        <div className="asset-task-entry">
          <button
            onClick={() =>
              void run(() => call("assetTask.open", { id: task.id }))
            }
          >
            打开制作窗口
          </button>
          <span>实时观察、标注与制作反馈</span>
        </div>
        {conversation}
      </div>
    ) : (
      conversation
    );
  }
  if (composing || (refs.length > 0 && !dismissedRefs))
    return (
      <section className="new-task-screen">
        <header>
          <button
            onClick={() => {
              setComposing(false);
              setDismissedRefs(true);
            }}
          >
            ‹ 看板
          </button>
          <h1>新任务</h1>
        </header>
        <div className="field">
          <span>任务目标</span>
          <PagedEditor label="任务目标" value={prompt} change={setPrompt} />
        </div>
        <div className="new-task-settings">
          <Field label="方向">
            <select
              aria-label="新任务方向"
              value={direction}
              onChange={(e) => setDirection(e.target.value as TaskDirection)}
            >
              {Object.entries(directions).map(([id, info]) => (
                <option key={id} value={id}>
                  {info.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="提示词">
            <select
              aria-label="标准任务提示词"
              value=""
              onChange={(e) => {
                const preset = presets[Number(e.target.value)];
                if (preset) {
                  const next = applyTaskCreationPreset(
                    mode,
                    prompt,
                    preset,
                    presets,
                  );
                  setPrompt(next.prompt);
                  setDirection(preset.direction);
                  setMode(next.mode);
                  if (preset.nativeMusic) setDecompose(false);
                }
              }}
            >
              <option value="" disabled>
                选择提示词
              </option>
              {presets.map((preset, i) => (
                <option
                  key={preset.label}
                  value={i}
                  disabled={preset.nativeMusic && !window.beaver.music}
                >
                  {preset.label}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <div className="new-task-settings">
          <Field label="停止条件">
            <input
              value={limits}
              onChange={(e) => setLimits(e.target.value)}
              placeholder="完成目标后停止"
            />
          </Field>
          <Field label="自动决策">
            <AutonomySelect
              label="新任务自动决策"
              inherit
              value={askRatio}
              change={setAskRatio}
            />
          </Field>
          <Field label="时限（分钟，0 为不限）">
            <input
              type="number"
              min={0}
              max={1440}
              value={minutes}
              onChange={(e) => setMinutes(Number(e.target.value))}
            />
          </Field>
        </div>
        {"__TAURI__" in window && (
          <label className="check">
            <input
              type="checkbox"
              checked={assetTask}
              onChange={(event) =>
                setMode(event.target.checked ? "asset" : "code")
              }
            />
            资产制作任务 · 独立 Blender 观察窗口与修改队列
          </label>
        )}
        <label className="check">
          <input
            type="checkbox"
            checked={decompose && !review && !assetTask}
            disabled={review || assetTask}
            onChange={(e) => setDecompose(e.target.checked)}
          />
          先追问并拆分为多个子任务
        </label>
        {!review && (
          <label className="check">
            <input
              type="checkbox"
              checked={autoAccept}
              onChange={(e) => setAutoAccept(e.target.checked)}
            />
            代码验收通过并安全合入后自动认可任务（取消后手动认可）
          </label>
        )}
        <label className="check">
          <input
            type="checkbox"
            checked={review}
            disabled={assetTask}
            onChange={(e) => setMode(e.target.checked ? "review" : "code")}
          />
          仅审查
        </label>
        {review && (
          <p role="status">
            当前为仅审查，不进入资产制作，也不会将文件修改合入项目。
          </p>
        )}
        <footer>
          <span>{refs.length ? `${refs.length} 份参考` : ""}</span>
          <button
            className="primary"
            disabled={busy || !prompt.trim()}
            onClick={() => {
              setBusy(true);
              void run(async () => {
                const next = await call<Task>("task.create", {
                  projectId,
                  askRatio,
                  prompt,
                  direction,
                  references: refs,
                  stopConditions: limits,
                  maxMinutes: minutes,
                  ...taskExecutionForMode(mode, decompose),
                  autoAccept,
                });
                setSelected(next.id);
                setPrompt("");
                setComposing(false);
                clearRefs();
              }).finally(() => setBusy(false));
            }}
          >
            {busy ? "正在创建…" : "发出任务"}
          </button>
        </footer>
      </section>
    );
  return (
    <div className="task-page task-board-page">
      {"__TAURI__" in window && (
        <div className="task-source-tabs" role="group" aria-label="任务类型">
          <button
            type="button"
            aria-pressed={taskSource === "legacy"}
            aria-controls="task-source-panel"
            onClick={() => setTaskSource("legacy")}
          >
            普通任务
          </button>
          <button
            type="button"
            aria-pressed={taskSource === "object"}
            aria-controls="task-source-panel"
            onClick={() => setTaskSource("object")}
          >
            对象任务
          </button>
        </div>
      )}
      <div className="task-source-panel" id="task-source-panel">
        {taskSource === "object" ? (
          <ObjectTasksPanel projectId={projectId} />
        ) : (
          <TaskBoard
            key={projectId}
            browse={boardBrowse}
            tasks={tasks}
            open={setSelected}
            create={() => setComposing(true)}
          />
        )}
      </div>
    </div>
  );
}
import { AutonomySelect } from "./AutonomySelect";
import type { AskRatio } from "../shared/autonomy";
