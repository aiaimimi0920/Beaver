import { Fragment, useId, useState } from "react";
import type { ObjectTaskDefinition } from "../../shared/object-task-revisions";
import { objectTaskRequirementLabels } from "./ObjectTaskRequirementField";

const fieldLabels = {
  requirement: "工作范围",
  title: "标题",
  prompt: "任务目标",
  acceptance: "验收要求",
  pendingPlanning: "尚待规划",
  dependsOn: "显式依赖",
} as const;
type Field = keyof typeof fieldLabels;
const fields = Object.keys(fieldLabels) as Field[];

export function changedDefinitionFields(
  before: ObjectTaskDefinition,
  after: ObjectTaskDefinition,
): Field[] {
  return fields.filter((field) =>
    field === "dependsOn"
      ? before.dependsOn.length !== after.dependsOn.length ||
        before.dependsOn.some((id, index) => id !== after.dependsOn[index])
      : before[field] !== after[field],
  );
}

function fieldValue(definition: ObjectTaskDefinition, field: Field) {
  switch (field) {
    case "requirement":
      return objectTaskRequirementLabels[definition.requirement];
    case "acceptance":
      return definition.acceptance || "未填写";
    case "pendingPlanning":
      return definition.pendingPlanning || "无已登记事项（不代表目标完成）";
    case "dependsOn":
      return definition.dependsOn.length ? (
        <ul>
          {definition.dependsOn.map((id) => (
            <li key={id}>
              <code>{id}</code>
            </li>
          ))}
        </ul>
      ) : (
        "无显式依赖"
      );
    default:
      return definition[field];
  }
}

function sameDependencyMembers(before: string[], after: string[]) {
  if (before.length !== after.length) return false;
  const old = new Set(before);
  return (
    old.size === before.length &&
    new Set(after).size === after.length &&
    after.every((id) => old.has(id))
  );
}

export function ObjectTaskDefinitionView({
  label,
  definition,
  visibleFields = fields,
}: {
  label: string;
  definition: ObjectTaskDefinition;
  visibleFields?: readonly Field[];
}) {
  return (
    <section className="object-task-definition-view" aria-label={label}>
      <h4>{label}</h4>
      <dl>
        {visibleFields.map((field) => (
          <Fragment key={field}>
            <dt>{fieldLabels[field]}</dt>
            <dd>{fieldValue(definition, field)}</dd>
          </Fragment>
        ))}
      </dl>
    </section>
  );
}

export function ObjectTaskDefinitionComparison({
  before,
  after,
}: {
  before: ObjectTaskDefinition;
  after: ObjectTaskDefinition;
}) {
  const id = useId();
  const [changesOnly, setChangesOnly] = useState(false);
  const changed = changedDefinitionFields(before, after);
  const canFilter = changed.length !== 0 && changed.length < fields.length;
  const filtered = changesOnly && canFilter;
  const visible = filtered ? changed : fields;
  const orderOnly =
    changed.includes("dependsOn") &&
    sameDependencyMembers(before.dependsOn, after.dependsOn);
  return (
    <>
      <section aria-label="任务定义变更摘要">
        <p>
          {changed.length
            ? "变更字段：" +
              changed
                .map((field) =>
                  field === "dependsOn" && orderOnly
                    ? "显式依赖（顺序调整）"
                    : fieldLabels[field],
                )
                .join("、")
            : "修订前后的任务定义内容一致。"}
        </p>
        {canFilter && (
          <button
            type="button"
            aria-pressed={filtered}
            aria-controls={id}
            onClick={() => setChangesOnly((value) => !value)}
          >
            只看变更字段
          </button>
        )}
        {filtered && (
          <small> · 已隐藏未变更字段，点击同一按钮可恢复完整对照。</small>
        )}
      </section>
      <div
        id={id}
        className="object-task-definition-comparison"
        aria-label="任务定义修订对比"
      >
        <ObjectTaskDefinitionView
          label="修订前"
          definition={before}
          visibleFields={visible}
        />
        <ObjectTaskDefinitionView
          label="修订后"
          definition={after}
          visibleFields={visible}
        />
      </div>
    </>
  );
}
