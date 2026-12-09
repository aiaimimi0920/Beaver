import type { ObjectAttemptCheckReport as Report } from "../../shared/object-attempt-checks";

const integrityRequired = "OBJECT_CHECK_INTEGRITY_REQUIRED";

export function ObjectAttemptRuleResults({
  report,
  summary = false,
}: {
  report: Report;
  summary?: boolean;
}) {
  const integrityFailed = !report.rules[0].passed;
  const rules = summary
    ? report.rules.filter((rule) => !rule.passed)
    : report.rules;
  return (
    <ul>
      {rules.map((rule) => {
        // The checker emits this exact prerequisite result before it starts
        // reading structure. Count/missing issues alone do not mean skipped.
        const skipped =
          integrityFailed &&
          rule.id === "code-structure" &&
          !rule.passed &&
          rule.filesChecked === 0 &&
          rule.issues.length === 1 &&
          rule.issues[0] === integrityRequired;
        const issues = summary
          ? skipped
            ? []
            : rule.issues.slice(0, 2)
          : rule.issues;
        return (
          <li key={rule.id} style={{ overflowWrap: "anywhere" }}>
            {rule.id === "checkpoint-integrity"
              ? "冻结内容完整性"
              : "改动代码结构"}
            ：{skipped ? "未执行" : rule.passed ? "通过" : "未通过"}
            {skipped && "（需先通过内容完整性检查）"}
            {!summary &&
              !skipped &&
              `（检查 ${rule.filesChecked} 项，规则版本 ${rule.version}）`}
            {!summary && skipped && `（规则版本 ${rule.version}）`}
            {issues.length > 0 && (
              <ul>
                {issues.map((issue, index) => (
                  <li key={index}>{issue}</li>
                ))}
              </ul>
            )}
            {!rule.passed && !skipped && issues.length === 0 && (
              <p>检查未返回具体原因。</p>
            )}
            {summary && !skipped && rule.issues.length > issues.length && (
              <p>
                另有 {rule.issues.length - issues.length}{" "}
                条，详见下方同一请求的完整报告。
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function ObjectAttemptCheckReport({ report }: { report: Report }) {
  const { projectId, requestId, target } = report.request;
  return (
    <article aria-label="冻结尝试技术报告">
      <p>
        {report.time} · {report.passed ? "技术检查通过" : "技术检查未通过"}
      </p>
      <p>
        项目：{projectId} · 对象：{target.objectId}
      </p>
      <p>
        中修：{target.taskId} · 精修：{target.fineTaskId}
      </p>
      <p>
        Run：{target.runId} · 尝试：{target.attemptId}
      </p>
      <p>
        请求 ID：{requestId} · 检查器版本：{report.runnerVersion}
      </p>
      <dl style={{ overflowWrap: "anywhere" }}>
        <dt>尝试摘要</dt>
        <dd>{report.attemptDigest}</dd>
        <dt>输入摘要</dt>
        <dd>{report.inputDigest}</dd>
        <dt>输出摘要</dt>
        <dd>{report.outputDigest}</dd>
      </dl>
      <ObjectAttemptRuleResults report={report} />
    </article>
  );
}
