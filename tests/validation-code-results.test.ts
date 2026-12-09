import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { CodeResults } from "../src/ui/validation/CodeResults";
import type { ValidationRun } from "../src/ui/validation/types";

type Case = NonNullable<ValidationRun["code"]>["cases"][number];
const run: ValidationRun = {
  id: "example-run",
  projectId: "example-project",
  taskId: null,
  releaseId: null,
  kind: "code",
  managed: true,
  createdAt: "2026-12-09T00:00:00Z",
  finishedAt: "2026-12-09T00:01:00Z",
  snapshotId: "example-snapshot",
  flow: null,
  baselineId: null,
  runnerVersion: "test-runner",
  engineVersion: "4.6",
  status: "completed",
  phase: "completed",
  completedSteps: 1,
  verdict: "fail",
  error: null,
  log: "",
  evidence: [],
  code: null,
  judgments: [],
  confirmations: [],
};

const passed = (id: number): Case => ({
  name: "scene-case-" + id,
  file: "res://tests/cases.gd",
  status: "pass",
  assertions: 2,
  message: "",
});

const report = (
  cases: Case[],
  counts = { passed: cases.length, failed: 0, skipped: 0 },
) =>
  renderToStaticMarkup(
    createElement(CodeResults, {
      run: {
        ...run,
        code: {
          gutVersion: "9.4.0",
          reportSha256: "1".repeat(64),
          outputSha256: "2".repeat(64),
          directories: ["res://tests"],
          exitCode: counts.failed ? 1 : 0,
          ...counts,
          cases,
        },
      },
    }),
  );
const resultRows = (markup: string) =>
  markup.match(/<tbody>(.*?)<\/tbody>/s)?.[1]?.match(/<tr>/g)?.length ?? 0;

test("reports without a verified GUT receipt retain the explicit no-result notice", () => {
  const html = renderToStaticMarkup(createElement(CodeResults, { run }));
  assert.match(html, /尚无有效 GUT 报告/);
  assert.doesNotMatch(html, /validation-good|<table/);
});

test("small reports keep exact test status, assertion count and diagnostic text without pagination", () => {
  const zero = { ...passed(2), assertions: 0 };
  const failure = {
    ...passed(4),
    status: "fail",
    message: "expected <smooth> at 镜面",
  };
  const skipped = { ...passed(3), status: "skip", assertions: 0 };
  const html = report([passed(1), zero, skipped, failure], {
    passed: 1,
    failed: 1,
    skipped: 2,
  });
  assert.equal(resultRows(html), 4);
  assert.match(html, /通过 1 · 失败 1 · 跳过 2 · 退出码 1/);
  assert.match(html, /scene-case-1<\/td><td class="validation-good">通过 · 2/);
  assert.match(html, /scene-case-2<\/td><td class="validation-bad">通过 · 0/);
  assert.match(html, /scene-case-3<\/td><td class="validation-bad">跳过 · 0/);
  assert.match(html, /expected &lt;smooth&gt; at 镜面/);
  assert.doesNotMatch(html, /筛选用例|用例结果分页/);
});

test("large reports keep the exact stored summary and bound default rendering to the first 100 in order", () => {
  const cases = Array.from({ length: 4501 }, (_, index) => passed(index + 1));
  const last = { ...passed(4501), status: "fail", message: "late marker" };
  cases[4500] = last;
  const html = report(cases, { passed: 4500, failed: 1, skipped: 0 });
  assert.equal(resultRows(html), 100);
  assert.match(html, /通过 4500 · 失败 1 · 跳过 0 · 退出码 1/);
  assert.match(html, /显示 1–100 \/ 4501 项/);
  assert.match(html, /第 1 \/ 46 页/);
  assert.match(html, /scene-case-1<\/td>.*scene-case-100<\/td>/s);
  assert.doesNotMatch(html, /scene-case-101<\/td>|late marker/);
  assert(html.indexOf("用例结果分页") < html.indexOf("<tbody>"));
});

test("exactly 100 cases stays on the original view; 101 cases exposes both filters and page controls", () => {
  const cases = Array.from({ length: 101 }, (_, index) => passed(index + 1));
  const single = report(cases.slice(0, 100));
  assert.equal(resultRows(single), 100);
  assert.doesNotMatch(single, /筛选用例|用例结果分页/);
  const paged = report(cases);
  assert.equal(resultRows(paged), 100);
  assert.match(paged, /筛选用例/);
  assert.match(paged, /第 1 \/ 2 页/);
});
