import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  ReleaseExportHistory,
  releaseExportRows,
} from "../src/ui/validation/ReleaseExportHistory";
import type { ReleaseCheck } from "../src/ui/validation/types";

const check: ReleaseCheck = {
  id: "release-a",
  projectId: "project-a",
  snapshotId: "snapshot-a",
  scopeId: "scope-a",
  preset: "Windows Desktop",
  visualRequired: true,
  policyVersion: "test",
  runIds: [],
  createdAt: "2026-12-05T00:00:00Z",
  ready: false,
  missing: [],
  excluded: [],
};
const receipt = {
  releaseCheckId: check.id,
  snapshotId: check.snapshotId,
  scopeId: check.scopeId,
  visualRequired: check.visualRequired,
  runtimeVerified: false,
  scope: "export-snapshot",
};
const oldPath = "C:\\Saved Artifacts\\旧作品";
const newPath = "C:\\Saved Artifacts\\最终包";
const success = {
  ...receipt,
  status: "verified",
  checkedAt: "2026-12-07T21:30:00Z",
  path: oldPath,
};

test("only matched export artifacts and failure reasons sort by historical check time", () => {
  const newest = {
    ...success,
    checkedAt: "2026-12-10T01:30:00+08:00",
    path: newPath,
  };
  const equivalentTime = {
    ...success,
    checkedAt: "2026-12-09T17:30:00Z",
    path: "later append",
  };
  const failure = {
    ...receipt,
    checkedAt: "2026-12-08T12:00:00Z",
    status: "failed",
    message: "缺少模板",
  };
  const result = releaseExportRows({
    ...check,
    exports: [newest, success, failure, equivalentTime],
  });
  assert.equal(result.skipped, 0);
  assert.deepEqual(
    result.rows.map(({ receipt }) =>
      receipt.status === "verified" ? receipt.path : receipt.message,
    ),
    ["later append", newPath, "缺少模板", oldPath],
  );
  assert.equal(check.ready, false);
});

test("foreign or misleading and undocumented receipt fields never become artifact paths", () => {
  const invalid = [
    { ...success, releaseCheckId: "other release" },
    { ...success, snapshotId: "other snapshot" },
    { ...success, scopeId: "other scope" },
    { ...success, visualRequired: false },
    { ...success, scope: "project-live" },
    { ...success, runtimeVerified: true },
    { ...success, checkedAt: "bad value" },
    { ...success, path: " " },
    { ...success, status: "failed" },
    null,
  ];
  assert.deepEqual(releaseExportRows({ ...check, exports: invalid }), {
    rows: [],
    skipped: invalid.length,
  });
  assert.deepEqual(releaseExportRows({ ...check, exports: success }), {
    rows: [],
    skipped: 1,
  });
});

test("no receipt is invented; closed history has no path or file-launch control", () => {
  const render = (item: ReleaseCheck) =>
    renderToStaticMarkup(createElement(ReleaseExportHistory, { check: item }));
  assert.match(render(check), /尚无此候选的导出记录/);
  const markup = render({ ...check, exports: [success] });
  assert.match(markup, />导出历史<\/summary>/);
  assert.ok(!markup.includes(oldPath));
  assert.doesNotMatch(markup, /<a\b|<button\b|<form\b/);
});
