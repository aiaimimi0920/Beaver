import { useContext, useEffect, useSyncExternalStore } from "react";
import type { ObjectAttemptChecks } from "./object-attempt-checks";
import {
  ObjectAttemptCheckReport,
  ObjectAttemptRuleResults,
} from "./ObjectAttemptCheckReport";
import { ObjectCheckNavigation } from "../validation/object-check-navigation";

export function ObjectAttemptCheckPanel({
  session,
  selectedRequestId,
}: {
  session: ObjectAttemptChecks;
  selectedRequestId?: string;
}) {
  const openReport = useContext(ObjectCheckNavigation);
  const state = useSyncExternalStore(
    session.subscribe,
    session.getSnapshot,
    session.getSnapshot,
  );
  useEffect(() => {
    void session.refresh();
    return session.cancel;
  }, [session]);
  const latest = state.reports.at(-1);
  const historyError =
    state.history.status === "unavailable" ? state.history.error : "";
  const receiptError = state.checkError;
  const selectedMissing =
    selectedRequestId &&
    !state.busy &&
    state.history.status === "ready" &&
    !state.reports.some(
      (report) => report.request.requestId === selectedRequestId,
    );
  return (
    <section aria-label="冻结尝试技术检查">
      <h4>技术检查</h4>
      <p>
        检查冻结输入、输出和初始基线的内容完整性，以及输出相对初始基线改动的代码结构。报告仅记录检查时的结果，不代表当前工作区状态或验收通过。
      </p>
      <button
        disabled={state.busy}
        onClick={() => {
          void session.run();
        }}
      >
        {state.retry ? "重试同一检查请求" : "发起新检查"}
      </button>
      <button
        disabled={state.busy}
        onClick={() => {
          void session.refresh();
        }}
      >
        刷新历史报告
      </button>
      {state.operation === "history" && (
        <p role="status">正在读取历史技术报告…</p>
      )}
      {state.operation === "check" && <p role="status">正在检查冻结内容…</p>}
      {historyError && state.operation !== "history" && (
        <p role="alert">
          无法读取历史技术报告：{historyError}。
          {latest && "下方保留已取得的冻结报告，不代表本次历史读取成功。"}
        </p>
      )}
      {state.retry && !state.busy && (
        <p role={receiptError ? "alert" : "status"}>
          尚未取得检查回执{receiptError ? "：" + receiptError : ""}
          。可重试同一请求，或刷新历史确认是否已保存。
        </p>
      )}
      {!state.busy &&
        !state.retry &&
        !latest &&
        (state.history.status === "ready" ? (
          <p>暂无技术报告。</p>
        ) : state.history.status === "unread" ? (
          <p>尚未读取技术报告。</p>
        ) : null)}
      {selectedMissing && (
        <p role="alert">
          找不到指定技术报告 {selectedRequestId}，不会由其他报告替代。
        </p>
      )}
      {latest && (
        <section aria-label="最近已取得的技术报告">
          <p style={{ overflowWrap: "anywhere" }}>
            {state.busy || state.retry || historyError
              ? "上次已取得报告"
              : "最近已取得报告"}
            ：{latest.passed ? "技术检查通过" : "技术检查未通过"} · 请求{" "}
            {latest.request.requestId}
          </p>
          {!latest.passed && (
            <ObjectAttemptRuleResults report={latest} summary />
          )}
        </section>
      )}
      {state.reports.length > 0 && (
        <ul aria-label="已取得的技术报告">
          {state.reports.map((report) => (
            <li key={report.request.requestId}>
              <details
                open={
                  selectedRequestId === report.request.requestId || undefined
                }
              >
                <summary style={{ overflowWrap: "anywhere" }}>
                  {report.time} ·{" "}
                  {report.passed ? "技术检查通过" : "技术检查未通过"} · 请求{" "}
                  {report.request.requestId}
                </summary>
                <ObjectAttemptCheckReport report={report} />
                {openReport && (
                  <button onClick={() => openReport(report.request)}>
                    在测试页查看此报告
                  </button>
                )}
              </details>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
