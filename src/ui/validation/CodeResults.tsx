import { useMemo, useState } from "react";
import type { ValidationRun } from "./types";

const pageSize = 100;
type CodeCase = NonNullable<ValidationRun["code"]>["cases"][number];

export function CodeResults({ run }: { run: ValidationRun }) {
  const report = run.code;
  if (!report)
    return (
      <p className="validation-notice">
        尚无有效 GUT 报告；缺少测试或运行失败均不会得到绿灯。
      </p>
    );
  return (
    <section>
      <h3>GUT {report.gutVersion}</h3>
      <p>
        通过 {report.passed} · 失败 {report.failed} · 跳过 {report.skipped} ·
        退出码 {report.exitCode ?? "未完成"}
      </p>
      <p className="muted">
        本次测试范围：{report.directories.join("、") || "未登记"}
        。通过仅代表此范围的实际用例与断言。
      </p>
      <CaseResults
        key={JSON.stringify([run.projectId, run.id, run.snapshotId])}
        cases={report.cases}
      />
    </section>
  );
}

const passedCase = (item: CodeCase) =>
  item.status === "pass" && item.assertions > 0;
const caseLabels: Record<string, string> = {
  pass: "通过",
  fail: "失败",
  skip: "跳过",
};

function CaseResults({ cases }: { cases: CodeCase[] }) {
  const [page, setPage] = useState(0);
  const [query, setQuery] = useState("");
  const [exceptions, setExceptions] = useState(false);
  const needle = query.trim().toLowerCase();
  const matches = useMemo(() => {
    if (!needle && !exceptions) return cases;
    return cases.filter(
      (item) =>
        (!exceptions || !passedCase(item)) &&
        (!needle ||
          item.file.toLowerCase().includes(needle) ||
          item.name.toLowerCase().includes(needle)),
    );
  }, [cases, needle, exceptions]);
  const pages = Math.max(1, Math.ceil(matches.length / pageSize));
  const currentPage = Math.min(page, pages - 1);
  const first = currentPage * pageSize;
  const end = Math.min(first + pageSize, matches.length);
  const controls = cases.length > pageSize || !!query || exceptions;
  return (
    <>
      {controls && (
        <div className="validation-toolbar">
          <label>
            筛选用例
            <input
              value={query}
              placeholder="用例名称或文件路径"
              onChange={(event) => {
                setQuery(event.currentTarget.value);
                setPage(0);
              }}
            />
          </label>
          <label>
            <input
              type="checkbox"
              checked={exceptions}
              onChange={(event) => {
                setExceptions(event.currentTarget.checked);
                setPage(0);
              }}
            />
            仅看失败、跳过或无断言
          </label>
          <span role="status">
            {matches.length
              ? `显示 ${first + 1}–${end} / ${matches.length} 项`
              : "没有匹配的用例"}
          </span>
        </div>
      )}
      {pages > 1 && (
        <nav className="validation-toolbar" aria-label="用例结果分页">
          <button
            type="button"
            disabled={currentPage === 0}
            onClick={() => setPage(currentPage - 1)}
          >
            上一页
          </button>
          <span>
            第 {currentPage + 1} / {pages} 页
          </span>
          <button
            type="button"
            disabled={currentPage + 1 === pages}
            onClick={() => setPage(currentPage + 1)}
          >
            下一页
          </button>
        </nav>
      )}
      <div className="validation-table-wrap">
        <table className="validation-table">
          <thead>
            <tr>
              <th>用例</th>
              <th>状态 / 断言</th>
              <th>文件与问题</th>
            </tr>
          </thead>
          <tbody>
            {matches.slice(first, end).map((item, index) => (
              <tr key={`${item.file}:${item.name}:${first + index}`}>
                <td>{item.name}</td>
                <td
                  className={
                    passedCase(item) ? "validation-good" : "validation-bad"
                  }
                >
                  {caseLabels[item.status] ?? item.status} · {item.assertions}
                </td>
                <td>
                  <code>{item.file}</code>
                  {item.message && <pre>{item.message}</pre>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
