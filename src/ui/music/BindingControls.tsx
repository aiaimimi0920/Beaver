import { useState } from "react";
import { errorMessage } from "../notification-state";
import { type Binding, busNames, editBinding } from "./performance-controls";

type Props = {
  source: string;
  rules: Binding[];
  events: string[];
  sections: string[];
  mixer: boolean;
  change?: (text: string) => void;
};

const states = { explore: "探索", tension: "紧张" };

function description(rule: Binding) {
  return [
    rule.state && states[rule.state],
    rule.section && "跳到 " + rule.section,
    rule.range &&
      (rule.target ? busNames[rule.target] : "附加轨强度") +
        " " +
        rule.range.join(" → ") +
        "%",
    rule.cue && "音效 " + rule.cue,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function BindingControls({
  source,
  rules,
  events,
  sections,
  mixer,
  change,
}: Props) {
  const [index, setIndex] = useState<number>();
  const [error, setError] = useState("");
  function apply(i: number, rule?: Binding) {
    try {
      change?.(editBinding(source, i, rule));
      setIndex(undefined);
      setError("");
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  function select(i?: number) {
    setIndex(i);
    setError("");
  }
  if (!change && !rules.length) return null;
  return (
    <details
      className="music-studio"
      open={!!rules.length || index !== undefined}
    >
      <summary>游戏绑定 · {rules.length} / 16</summary>
      {rules.map((rule, i) => (
        <div className="music-line" key={rule.signal}>
          <strong>{rule.signal}</strong> {description(rule)}
          {change && <button onClick={() => select(i)}>修改</button>}
        </div>
      ))}
      {change && index === undefined && rules.length < 16 && (
        <button onClick={() => select(rules.length)}>添加游戏绑定</button>
      )}
      {change && index !== undefined && (
        <EditRule
          key={index}
          initial={rules[index]}
          events={events}
          sections={sections}
          mixer={mixer}
          cancel={() => select()}
          apply={(rule) => apply(index, rule)}
        />
      )}
      {error && <div role="alert">{error}</div>}
      <small>
        在「实演与记录」中测试。游戏接入后调用 BeaverMusic.dispatch(信号名,
        输入值)，输入值为 0 到
        1。跳段从下个可用小节开始，连续控制建议只选数值映射。
      </small>
    </details>
  );
}

function EditRule({
  initial,
  events,
  sections,
  mixer,
  cancel,
  apply,
}: {
  initial?: Binding;
  events: string[];
  sections: string[];
  mixer: boolean;
  cancel: () => void;
  apply: (rule?: Binding) => void;
}) {
  const [rule, set] = useState<Binding>(
    initial ?? { signal: "", state: "tension", range: [20, 100] },
  );
  const endpoints = rule.range;
  return (
    <>
      <div className="music-line">
        <label>
          信号名{" "}
          <input
            placeholder="例如 danger"
            maxLength={24}
            value={rule.signal}
            onChange={(e) => set({ ...rule, signal: e.target.value })}
          />
        </label>
        <label>
          编曲{" "}
          <select
            value={rule.state ?? ""}
            onChange={(e) =>
              set({
                ...rule,
                state: (e.target.value || undefined) as Binding["state"],
              })
            }
          >
            <option value="">保持</option>
            <option value="explore">探索</option>
            <option value="tension">紧张</option>
          </select>
        </label>
        <label>
          乐段{" "}
          <select
            value={rule.section ?? ""}
            onChange={(e) =>
              set({ ...rule, section: e.target.value || undefined })
            }
          >
            <option value="">顺序演奏</option>
            {sections.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <label>
          音效{" "}
          <select
            value={rule.cue ?? ""}
            onChange={(e) => set({ ...rule, cue: e.target.value || undefined })}
          >
            <option value="">不触发</option>
            {["pickup", ...events].map((event) => (
              <option key={event}>{event}</option>
            ))}
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={!!endpoints}
            onChange={(e) =>
              set({
                ...rule,
                target: undefined,
                range: e.target.checked ? [0, 100] : undefined,
              })
            }
          />
          数值映射
        </label>
        {endpoints && mixer && (
          <label>
            控制目标{" "}
            <select
              value={rule.target ?? ""}
              onChange={(e) =>
                set({
                  ...rule,
                  target: (e.target.value || undefined) as Binding["target"],
                })
              }
            >
              <option value="">附加轨强度</option>
              {Object.entries(busNames).map(([key, name]) => (
                <option key={key} value={key}>
                  {name}音量
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {endpoints && (
        <div className="music-parameters">
          {([0, 1] as const).map((i) => (
            <label key={i}>
              输入 {i} 时{rule.target ? busNames[rule.target] : "强度"}{" "}
              <output>{endpoints[i]}%</output>
              <input
                type="range"
                min={0}
                max={100}
                value={endpoints[i]}
                onChange={(e) => {
                  const range: [number, number] = [...endpoints];
                  range[i] = e.target.valueAsNumber;
                  set({ ...rule, range });
                }}
              />
            </label>
          ))}
        </div>
      )}
      <div className="music-line">
        <button onClick={() => apply(rule)}>应用到草稿</button>
        <button onClick={cancel}>取消</button>
        {initial && <button onClick={() => apply()}>移除绑定</button>}
      </div>
    </>
  );
}

export function BindingPad({
  rules,
  ready,
  send,
}: {
  rules: Binding[];
  ready: boolean;
  send: (input: { signal: string; value: number }) => void;
}) {
  const [value, set] = useState(100);
  if (!rules.length) return null;
  return (
    <div className="music-line">
      <label>
        游戏输入 {(value / 100).toFixed(2)}{" "}
        <input
          type="range"
          min={0}
          max={100}
          value={value}
          onChange={(e) => set(e.target.valueAsNumber)}
        />
      </label>
      {rules.map((rule) => (
        <button
          key={rule.signal}
          title={description(rule)}
          disabled={!ready}
          onClick={() => send({ signal: rule.signal, value: value / 100 })}
        >
          {rule.signal}
        </button>
      ))}
    </div>
  );
}
