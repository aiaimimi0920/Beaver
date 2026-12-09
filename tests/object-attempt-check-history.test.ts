import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  type ObjectAttemptCheckReport,
  type ObjectAttemptCheckRequest,
} from "../src/shared/object-attempt-checks";
import { matchesAttemptCheck } from "../src/ui/object-tasks/ObjectAttemptCheckHistory";
import { ObjectTaskExecutionDialog } from "../src/ui/object-tasks/ObjectTaskExecutionDialog";
import { execution, session } from "./fixtures/object-attempts";

const review = execution("awaitingGate");
review.attempt.target.attemptId = "current-review";
review.definition.title = "Current review";
const first = execution("failed");
first.definition.title = "Earlier failure";
const second = execution("interrupted");
second.attempt.target.attemptId = "interrupted-attempt";
second.definition.title = "Earlier interruption";

const locator: ObjectAttemptCheckRequest = {
  projectId: first.attempt.projectId,
  requestId: "selected-check",
  target: { ...first.attempt.target },
};

function render(
  controller: ReturnType<typeof session>,
  initialCheck?: ObjectAttemptCheckRequest,
): string {
  return renderToStaticMarkup(
    createElement(ObjectTaskExecutionDialog, {
      session: controller,
      close: () => {},
      initialCheck,
    }),
  );
}

function configured(reports: ObjectAttemptCheckReport[] = []) {
  const methods: string[] = [];
  const requestedChecks: string[] = [];
  const controller = session(async (method) => {
    methods.push(method);
    if (method === "objectTask.attempts") return [first, second, review];
    if (method === "objectTask.attemptChecks") return reports;
    throw new Error(method);
  });
  const checksFor = controller.checksFor.bind(controller);
  controller.checksFor = (attempt) => {
    requestedChecks.push(attempt.target.attemptId);
    return checksFor(attempt);
  };
  return { controller, methods, requestedChecks };
}

test("failed and stopped histories start collapsed without even preparing their check sessions", async () => {
  const { controller, methods, requestedChecks } = configured();
  assert.equal(await controller.refresh(), true);
  const html = render(controller);
  assert.equal((html.match(/历史技术检查（展开读取）/g) ?? []).length, 2);
  assert.equal((html.match(/aria-label="冻结尝试技术检查"/g) ?? []).length, 1);
  assert.match(html, /Earlier failure[\s\S]+执行失败/);
  assert.match(html, /Earlier interruption[\s\S]+已中断/);
  assert.match(html, /Current review[\s\S]+等待验收[\s\S]+发起新检查/);
  assert.deepEqual(new Set(requestedChecks), new Set(["current-review"]));
  assert.deepEqual(methods, ["objectTask.attempts"]);
});

test("receipt deep links require the exact project and every target value, not just the attempt ID", async () => {
  assert.equal(
    matchesAttemptCheck(first.attempt, structuredClone(locator)),
    true,
  );
  assert.equal(matchesAttemptCheck(execution().attempt, locator), false);
  const { controller, requestedChecks } = configured();
  assert.equal(await controller.refresh(), true);
  const rejected = [
    { ...locator, projectId: "other" },
    ...Object.entries(locator.target).map(([field, value]) => ({
      ...locator,
      target: {
        ...locator.target,
        [field]: typeof value === "number" ? value + 1 : "wrong-target",
      },
    })),
  ];
  for (const request of rejected) {
    assert.equal(matchesAttemptCheck(first.attempt, request), false);
    const html = render(controller, request);
    assert.match(html, /指定尝试不存在或没有匹配的冻结输出/);
    assert.doesNotMatch(html, /测试页所选尝试|aria-current="true"/);
  }
  assert.deepEqual(new Set(requestedChecks), new Set(["current-review"]));
});

test("a linked failed attempt shows the selected saved receipt while its siblings remain unread", async () => {
  const selected: ObjectAttemptCheckReport = {
    request: locator,
    runnerVersion: 1,
    time: "2026-01-01T00:00:00.000Z",
    attemptDigest: "a".repeat(64),
    inputDigest: "b".repeat(64),
    outputDigest: "c".repeat(64),
    passed: true,
    rules: [
      {
        id: "checkpoint-integrity",
        version: 1,
        passed: true,
        issues: [],
        filesChecked: 8,
      },
      {
        id: "code-structure",
        version: 1,
        passed: true,
        issues: [],
        filesChecked: 1,
      },
    ],
  };
  const { controller, methods, requestedChecks } = configured([selected]);
  assert.equal(await controller.refresh(), true);
  await controller.checksFor(first.attempt).refresh();
  const linked = render(controller, locator);
  assert.match(linked, /<details open=""><summary>历史技术检查<\/summary>/);
  assert.match(linked, /测试页所选尝试 · 报告 selected-check/);
  assert.match(linked, /<details open=""><summary[^>]*>[^<]*selected-check/);
  assert.equal((linked.match(/历史技术检查（展开读取）/g) ?? []).length, 1);
  assert.deepEqual(
    new Set(requestedChecks),
    new Set(["attempt-1", "current-review"]),
  );
  assert.doesNotMatch(linked, /指定尝试不存在|找不到指定技术报告/);
  const missing = render(controller, {
    ...locator,
    requestId: "missing-check",
  });
  assert.match(missing, /找不到指定技术报告 missing-check/);
  assert.doesNotMatch(
    missing,
    /<details open=""><summary[^>]*>[^<]*selected-check/,
  );
  assert.deepEqual(methods, [
    "objectTask.attempts",
    "objectTask.attemptChecks",
  ]);
});
