import assert from "node:assert/strict";
import test from "node:test";
import {
  isTaskResourceDownloadLimit,
  taskResourceDownloadBytes,
} from "../src/ui/TaskResourceDownload";

const reason = "文件超过 500 KB，请在工作副本中查看";
const path = "models/small.bin";

test("only the canonical resource size refusal offers the work copy", () => {
  assert.equal(isTaskResourceDownloadLimit(reason), true);
  assert.equal(isTaskResourceDownloadLimit(new Error(reason)), true);
  for (const other of [
    reason + "，请重试",
    "前缀：" + reason,
    { message: reason },
    "读取权限拒绝",
    "文件超过 500 KB",
    undefined,
  ])
    assert.equal(isTaskResourceDownloadLimit(other), false);
});

test("small original file downloads require matching path, reported bytes and complete data", () => {
  const source = Buffer.alloc(512000, 19);
  const receipt = {
    path,
    bytes: source.length,
    base64: source.toString("base64"),
  };
  assert.deepEqual(
    Buffer.from(taskResourceDownloadBytes(receipt, path)),
    source,
  );
  assert.equal(
    taskResourceDownloadBytes({ path, bytes: 0, base64: "" }, path).length,
    0,
  );
  for (const bad of [
    null,
    { ...receipt, path: "other.bin" },
    { ...receipt, bytes: -1 },
    { ...receipt, bytes: 512001 },
    { ...receipt, bytes: 512000.5 },
    { ...receipt, base64: "AA==" },
    { path, bytes: 2, base64: "AA==" },
  ])
    assert.throws(() => taskResourceDownloadBytes(bad, path));
});
