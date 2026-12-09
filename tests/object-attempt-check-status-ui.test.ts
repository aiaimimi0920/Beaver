import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { ObjectAttemptCheckReport as CheckReport } from "../src/shared/object-attempt-checks";
import { ObjectAttemptChecks } from "../src/ui/object-tasks/object-attempt-checks";
import { ObjectAttemptCheckPanel } from "../src/ui/object-tasks/ObjectAttemptCheckPanel";
import { ObjectAttemptCheckReport } from "../src/ui/object-tasks/ObjectAttemptCheckReport";
import { deferred, execution } from "./fixtures/object-attempts";

const attempt = execution("awaitingGate").attempt;
const historicalError = "OBJECT_CHECK_RECORD_CHANGED";
const integrityError = "OBJECT_CHECK_HASH_MISMATCH <assets/hero.glb>";
const prerequisite = "OBJECT_CHECK_INTEGRITY_REQUIRED";
const issue = "actors/hero.gd: 751 effective lines";

const report = (
  requestId: string,
  outcome: "pass" | "integrity" | "structure",
): CheckReport => ({
  request: { projectId: "p", requestId, target: attempt.target },
  runnerVersion: 1,
  time: "2026-12-09T10:00:00.000Z",
  attemptDigest: "a".repeat(64),
  inputDigest: "b".repeat(64),
  outputDigest: "c".repeat(64),
  passed: outcome === "pass",
  rules: [
    {
      id: "checkpoint-integrity",
      version: 1,
      passed: outcome !== "integrity",
      issues: outcome === "integrity" ? [integrityError] : [],
      filesChecked: outcome === "integrity" ? 0 : 3,
    },
    {
      id: "code-structure",
      version: 1,
      passed: outcome === "pass",
      issues:
        outcome === "integrity"
          ? [prerequisite]
          : outcome === "structure"
            ? [issue]
            : [],
      filesChecked: outcome === "integrity" ? 0 : 1,
    },
  ],
});

const panel = (session: ObjectAttemptChecks, selectedRequestId?: string) =>
  renderToStaticMarkup(
    createElement(ObjectAttemptCheckPanel, { session, selectedRequestId }),
  );
const fullReport = (saved: CheckReport) =>
  renderToStaticMarkup(
    createElement(ObjectAttemptCheckReport, { report: saved }),
  );

test("latest failure explains a skipped prerequisite without opening or replacing saved history", async () => {
  const earlier = report("old-pass", "pass");
  const latest = report("current-fail", "integrity");
  const calls: string[] = [];
  const session = new ObjectAttemptChecks("p", attempt, async (method) => {
    calls.push(method);
    return [earlier, latest];
  });
  await session.refresh();
  const markup = panel(session);
  const visible = markup.split("<details")[0]!;
  assert.match(visible, /current-fail/);
  assert.match(visible, /冻结内容完整性：未通过/);
  assert.match(visible, /OBJECT_CHECK_HASH_MISMATCH &lt;assets\/hero\.glb&gt;/);
  assert.match(visible, /改动代码结构：未执行/);
  assert.doesNotMatch(visible, /old-pass|改动代码结构：未通过/);
  assert.match(markup, /old-pass/);
  assert.match(markup, new RegExp(prerequisite));
  assert.match(markup, new RegExp(latest.outputDigest));
  assert.doesNotMatch(markup, /<details open/);
  assert.deepEqual(session.getSnapshot().reports, [earlier, latest]);
  assert.deepEqual(calls, ["objectTask.attemptChecks"]);
});

test("shared detail preserves an actual structure failure and exact raw refusal", () => {
  const failed = report("real-structure-failure", "structure");
  assert.match(fullReport(failed), /改动代码结构：未通过/);
  assert.ok(fullReport(failed).includes(issue));
  const skipped = report("not-run", "integrity");
  assert.match(fullReport(skipped), /改动代码结构：未执行/);
  assert.match(fullReport(skipped), new RegExp(prerequisite));
  const independent = structuredClone(skipped);
  independent.rules[1].issues.push(issue);
  assert.match(fullReport(independent), /改动代码结构：未通过/);
  assert.ok(fullReport(independent).includes(issue));
  const checked = structuredClone(skipped);
  checked.rules[1] = {
    ...checked.rules[1],
    passed: true,
    issues: [],
    filesChecked: 2,
  };
  assert.match(fullReport(checked), /改动代码结构：通过/);
  assert.match(fullReport(checked), /技术检查未通过/);
});

test("only a confirmed empty history is empty, and refused reads retain prior receipts", async () => {
  const pending = deferred<unknown>();
  const saved = report("previous-pass", "pass");
  let response: () => Promise<unknown> = () => pending.promise;
  const session = new ObjectAttemptChecks("p", attempt, async () => response());
  assert.match(panel(session), /尚未读取技术报告/);
  assert.doesNotMatch(panel(session), /暂无技术报告/);
  const reading = session.refresh();
  assert.match(panel(session), /正在读取历史技术报告/);
  assert.doesNotMatch(panel(session), /暂无技术报告/);
  pending.reject(new Error(historicalError));
  await reading;
  const failed = panel(session, "requested-historical");
  assert.match(failed, /无法读取历史技术报告/);
  assert.ok(failed.includes(historicalError));
  assert.doesNotMatch(failed, /暂无技术报告|找不到指定技术报告/);

  response = async () => [];
  await session.refresh();
  assert.match(panel(session), /暂无技术报告/);
  assert.match(panel(session, "requested-historical"), /找不到指定技术报告/);
  response = async () => [saved];
  await session.refresh();
  assert.match(panel(session, saved.request.requestId), /<details open="">/);
  response = async () => {
    throw new Error(historicalError);
  };
  await session.refresh();
  const readUnavailable = panel(session, saved.request.requestId);
  assert.match(readUnavailable, /无法读取历史技术报告/);
  assert.match(readUnavailable, /下方保留已取得的冻结报告/);
  assert.match(readUnavailable, /previous-pass/);
  assert.match(readUnavailable, /<details open="">/);
  assert.doesNotMatch(readUnavailable, /暂无技术报告/);
  assert.deepEqual(session.getSnapshot().reports, [saved]);
});

test("check in progress and unconfirmed receipt do not become a refusal or empty result", async () => {
  const pending = deferred<unknown>();
  const shared: { method: string; input: unknown }[] = [];
  const session = new ObjectAttemptChecks(
    "p",
    attempt,
    async (method, input) => {
      shared.push({ method, input });
      if (method === "objectTask.attemptChecks") return [];
      if (shared.length === 2) return pending.promise;
      return report("check-retry", "pass");
    },
    () => "check-retry",
  );
  await session.refresh();
  const running = session.run();
  assert.match(panel(session), /正在检查冻结内容/);
  pending.reject(new Error("response lost"));
  await running;
  const uncertain = panel(session);
  assert.match(uncertain, /尚未取得检查回执/);
  assert.match(uncertain, /response lost/);
  assert.match(uncertain, /重试同一检查请求/);
  assert.doesNotMatch(
    uncertain,
    /无法读取历史技术报告|暂无技术报告|技术检查未通过/,
  );
  await session.run();
  assert.deepEqual(shared[1], shared[2]);
  assert.match(panel(session), /技术检查通过/);
  assert.doesNotMatch(panel(session), /尚未取得检查回执/);
});
