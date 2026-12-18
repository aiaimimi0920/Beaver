import assert from "node:assert/strict";
import test from "node:test";
import { validateTake } from "../src/ui/music/take-import";

test("导入和提谱共用原生重放校验，保留原始文本，关闭会话而不渲染", async () => {
  const score = '{\r\n  "format": "beaver.music/1"\r\n}\r\n';
  const record =
    JSON.stringify({
      format: "beaver.take/1",
      frames: 123000,
      source: score,
      events: [[0, { state: "explore" }]],
    }) + "\r\n";
  for (const input of [record, new File([record], "夜班.BTAKE")]) {
    const calls: unknown[] = [];
    const result = await validateTake(input, async (req) => {
      calls.push(req);
      return req.op === "open"
        ? new Uint32Array([337]).buffer
        : new ArrayBuffer(0);
    });
    assert.deepEqual(calls, [
      { op: "open", replay: true, source: record },
      { op: "close", save: false, id: 337 },
    ]);
    assert.deepEqual(result, {
      text: record,
      score,
      events: 1,
      seconds: 2.5625,
    });
  }
});

test("错误的扩展名、大小和编码在进入原生重放之前拒绝", async () => {
  let requests = 0;
  for (const file of [
    new File(["{}"], "name.btake.txt"),
    new File([], "empty.btake"),
    new File([new Uint8Array(262145)], "large.btake"),
    new File([new Uint8Array([0xef, 0xbb, 0xbf]), "{}"], "bom.btake"),
    new File([new Uint8Array([0xff])], "broken.btake"),
    "\ud800",
  ]) {
    await assert.rejects(validateTake(file, async () => requests++));
  }
  assert.equal(requests, 0);
});

test("不在原生编译失败或回执无效时提取未经核对的乐谱", async () => {
  const text = JSON.stringify({
    format: "beaver.take/1",
    frames: 1,
    source: "{}",
    events: [],
  });
  await assert.rejects(
    validateTake(text, async () => {
      throw new Error("演奏乐谱摘要或种子不匹配");
    }),
    /摘要/,
  );
  for (const id of [0, 3]) {
    await assert.rejects(
      validateTake(text, async () => new Uint32Array([id]).buffer),
      id ? /检查已结束/ : /编号无效/,
    );
  }
});
