import {
  memo,
  useCallback,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { Field } from "../components";
import { defaultStep, type Step } from "./flow";
import {
  editFlowStepRows,
  flowStepRowIndex,
  initialFlowStepRowIds,
} from "./flow-step-rows";

const kinds: Record<Step["kind"], string> = {
  wait: "等待帧",
  action: "游戏动作",
  key: "键盘按键",
  click: "点击节点",
  waitFor: "等待节点状态",
  capture: "采集画面",
};

export function focusInvalidStepJson(form: HTMLFormElement | null) {
  const field = form?.querySelector<HTMLInputElement>(
    'input[data-flow-step-json][aria-invalid="true"]',
  );
  if (!field) return false;
  field.focus();
  field.reportValidity();
  return true;
}

function JsonValue({
  value,
  change,
}: {
  value: unknown;
  change: (value: unknown) => void;
}) {
  const [text, setText] = useState(() => JSON.stringify(value) ?? "");
  const [invalid, setInvalid] = useState(!text);
  const warning = useId();
  return (
    <div>
      <Field label="预期值（JSON）">
        <input
          value={text}
          data-flow-step-json=""
          aria-invalid={invalid}
          aria-describedby={invalid ? warning : undefined}
          onChange={(e) => {
            const value = e.currentTarget.value;
            setText(value);
            let parsed: unknown;
            try {
              parsed = JSON.parse(value);
            } catch {
              setInvalid(true);
              return;
            }
            setInvalid(false);
            change(parsed);
          }}
          required
          pattern={invalid ? "(?!)" : undefined}
        />
      </Field>
      {invalid && (
        <small id={warning} role="status">
          预期值不是有效的 JSON。修正后才能保存或切换高级编辑。
        </small>
      )}
    </div>
  );
}

export function StepsEditor({
  steps,
  change,
}: {
  steps: Step[];
  change: (steps: Step[]) => void;
}) {
  // FlowEditor replaces the whole list only by leaving this form (advanced
  // mode or explicit roaming regeneration). Other edits keep row identity.
  const [rowIds, setRowIds] = useState(() => initialFlowStepRowIds(steps));
  const latest = useRef({ steps, rowIds, change });
  useLayoutEffect(() => {
    latest.current = { steps, rowIds, change };
  }, [steps, rowIds, change]);
  const editList = useCallback(
    (edit: Parameters<typeof editFlowStepRows>[2]) => {
      const current = latest.current;
      const next = editFlowStepRows(current.steps, current.rowIds, edit);
      if (!next) return;
      setRowIds(next.rows);
      current.change(next.steps);
    },
    [],
  );
  const changeRow = useCallback((rowId: number, step: Step) => {
    const current = latest.current;
    const index = flowStepRowIndex(current.steps, current.rowIds, rowId);
    if (index < 0) return;
    current.change(current.steps.map((old, i) => (i === index ? step : old)));
  }, []);
  const editRow = useCallback(
    (rowId: number, kind: "remove" | "moveUp") => {
      const current = latest.current;
      const index = flowStepRowIndex(current.steps, current.rowIds, rowId);
      if (index >= 0) editList({ kind, index });
    },
    [editList],
  );
  return (
    <fieldset className="validation-steps">
      <legend>动作与采集点</legend>
      <p className="muted">
        节点路径相对游戏场景；优先等待状态，再采集画面。按下动作后请添加释放动作。
      </p>
      {steps.map((step, index) => (
        <StepEditorRow
          key={rowIds.ids[index]}
          rowId={rowIds.ids[index]!}
          step={step}
          index={index}
          changeRow={changeRow}
          editRow={editRow}
        />
      ))}
      <div className="validation-toolbar">
        <button
          type="button"
          onClick={() =>
            editList({ kind: "append", step: defaultStep("action") })
          }
        >
          添加动作
        </button>
        <button
          type="button"
          onClick={() =>
            editList({ kind: "append", step: defaultStep("waitFor") })
          }
        >
          添加状态等待
        </button>
        <button
          type="button"
          onClick={() =>
            editList({ kind: "append", step: defaultStep("capture") })
          }
        >
          添加采集点
        </button>
      </div>
    </fieldset>
  );
}

const StepEditorRow = memo(function StepEditorRow({
  rowId,
  step,
  index,
  changeRow,
  editRow,
}: {
  rowId: number;
  step: Step;
  index: number;
  changeRow: (rowId: number, step: Step) => void;
  editRow: (rowId: number, operation: "remove" | "moveUp") => void;
}) {
  const replace = (next: Step) => changeRow(rowId, next);
  return (
    <div className="validation-step">
      <div className="validation-toolbar">
        <b>{index + 1}</b>
        <Field label="步骤标识">
          <input
            required
            value={step.id}
            onChange={(e) => replace({ ...step, id: e.target.value })}
          />
        </Field>
        <Field label="操作">
          <select
            value={step.kind}
            onChange={(e) =>
              replace({
                ...defaultStep(e.target.value as Step["kind"], step.id),
                references: step.references,
              })
            }
          >
            {Object.entries(kinds).map(([kind, title]) => (
              <option key={kind} value={kind}>
                {title}
              </option>
            ))}
          </select>
        </Field>
        <button
          type="button"
          disabled={!index}
          onClick={() => editRow(rowId, "moveUp")}
        >
          上移
        </button>
        <button type="button" onClick={() => editRow(rowId, "remove")}>
          移除
        </button>
      </div>
      <div className="validation-form-grid">
        {step.kind === "wait" && (
          <Field label="等待帧数">
            <input
              type="number"
              min={1}
              required
              value={step.frames}
              onChange={(e) =>
                replace({ ...step, frames: Number(e.target.value) })
              }
            />
          </Field>
        )}
        {step.kind === "action" && (
          <Field label="Input Map 动作">
            <input
              required
              value={step.name}
              onChange={(e) => replace({ ...step, name: e.target.value })}
            />
          </Field>
        )}
        {step.kind === "key" && (
          <Field label="Godot Key 数值">
            <input
              type="number"
              min={1}
              required
              value={step.code}
              onChange={(e) =>
                replace({ ...step, code: Number(e.target.value) })
              }
            />
          </Field>
        )}
        {(step.kind === "action" || step.kind === "key") && (
          <Field label="状态">
            <select
              value={String(step.pressed)}
              onChange={(e) =>
                replace({
                  ...step,
                  pressed: e.target.value === "true",
                })
              }
            >
              <option value="true">按下</option>
              <option value="false">释放</option>
            </select>
          </Field>
        )}
        {(step.kind === "click" || step.kind === "waitFor") && (
          <Field label="节点路径">
            <input
              required
              value={step.node}
              onChange={(e) => replace({ ...step, node: e.target.value })}
            />
          </Field>
        )}
        {step.kind === "waitFor" && (
          <>
            <Field label="属性">
              <input
                required
                value={step.property}
                onChange={(e) => replace({ ...step, property: e.target.value })}
              />
            </Field>
            <JsonValue
              value={step.equals}
              change={(equals) => replace({ ...step, equals })}
            />
            <Field label="超时帧数">
              <input
                type="number"
                min={1}
                required
                value={step.timeout}
                onChange={(e) =>
                  replace({
                    ...step,
                    timeout: Number(e.target.value),
                  })
                }
              />
            </Field>
          </>
        )}
      </div>
    </div>
  );
});
