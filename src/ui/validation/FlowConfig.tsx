import { Field } from "../components";
import type { Definition } from "./flow";
import { FlowLineListField } from "./FlowLineListField";
import { FlowNumberField } from "./FlowNumberField";

export function FlowConfig({
  definition,
  change,
}: {
  definition: Definition;
  change: (value: Definition) => void;
}) {
  const config = definition.config;
  const update = (values: Partial<Definition["config"]>) =>
    change({ ...definition, config: { ...config, ...values } });
  const roaming = definition.roaming;
  return (
    <>
      <fieldset>
        <legend>运行配置</legend>
        <div className="validation-form-grid">
          <Field label="宽度">
            <FlowNumberField
              min={64}
              max={3840}
              value={config.width}
              change={(width) => update({ width })}
            />
          </Field>
          <Field label="高度">
            <FlowNumberField
              min={64}
              max={2160}
              value={config.height}
              change={(height) => update({ height })}
            />
          </Field>
          <Field label="帧率">
            <FlowNumberField
              min={1}
              max={60}
              value={config.fps}
              change={(fps) => update({ fps })}
            />
          </Field>
          <Field label="随机种子">
            <FlowNumberField
              min={0}
              max={4294967295}
              value={config.seed}
              change={(seed) => update({ seed })}
            />
          </Field>
          <Field label="语言">
            <input
              required
              value={config.locale}
              onChange={(e) => update({ locale: e.target.value })}
            />
          </Field>
          <Field label="相似度阈值">
            <FlowNumberField
              min={0.8}
              max={1}
              step={0.001}
              value={config.threshold}
              change={(threshold) => update({ threshold })}
            />
          </Field>
        </div>
        <Field label="初始存档（项目相对路径，每行一项）">
          <FlowLineListField
            items={config.saves}
            onItems={(saves) => update({ saves })}
          />
        </Field>
        <label className="check">
          <input
            type="checkbox"
            checked={definition.video}
            onChange={(e) => change({ ...definition, video: e.target.checked })}
          />
          录制真实过程视频（需要 FFmpeg）
        </label>
      </fieldset>
      {definition.category === "roaming" && (
        <fieldset>
          <legend>固定漫游路线</legend>
          <p className="muted">
            保存时将随机动作固化。后续重跑使用相同路线；探索新路线会保留原流程。
          </p>
          {!roaming && (
            <button
              type="button"
              onClick={() =>
                change({
                  ...definition,
                  roaming: {
                    actions: ["ui_left", "ui_right"],
                    rounds: 5,
                    minFrames: 15,
                    maxFrames: 60,
                    setup: [],
                  },
                  steps: [],
                })
              }
            >
              配置随机漫游
            </button>
          )}
          {roaming && (
            <>
              <Field label="可用游戏动作（每行一项）">
                <FlowLineListField
                  required
                  items={roaming.actions}
                  onItems={(actions) =>
                    change({
                      ...definition,
                      roaming: { ...roaming, actions },
                    })
                  }
                />
              </Field>
              <div className="validation-form-grid">
                {(
                  [
                    ["rounds", "动作轮数"],
                    ["minFrames", "最短持续帧"],
                    ["maxFrames", "最长持续帧"],
                  ] as const
                ).map(([key, title]) => (
                  <Field key={key} label={title}>
                    <FlowNumberField
                      min={1}
                      value={roaming[key]}
                      change={(value) =>
                        change({
                          ...definition,
                          roaming: { ...roaming, [key]: value },
                        })
                      }
                    />
                  </Field>
                ))}
              </div>
              {definition.steps.length > 0 && (
                <button
                  type="button"
                  onClick={() => change({ ...definition, steps: [] })}
                >
                  按上述配置重新生成路线（保存后形成新版本）
                </button>
              )}
            </>
          )}
        </fieldset>
      )}
    </>
  );
}
