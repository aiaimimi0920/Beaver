const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

function fixture(reply, text = "  Correct right-side captures.  ") {
  const elements = new Map();
  const element = (id) => {
    if (!elements.has(id)) elements.set(id, { value: "", disabled: false });
    return elements.get(id);
  };
  element("role").value = "user";
  element("task").value = "parent-1";
  element("goal").value = text;
  const calls = [];
  const context = {
    document: { getElementById: element, querySelectorAll: () => [] },
    createNprUpgradeActions: () => ({ canUpgrade: () => false }),
    window: {
      beaver: {
        call: async (method, input) => {
          calls.push({ method, input });
          assert.equal(method, "task.continue");
          return reply ? reply(input) : null;
        },
      },
    },
  };
  vm.runInNewContext(
    fs.readFileSync(path.join(__dirname, "renderer.js"), "utf8"),
    context,
  );
  return { calls, element };
}

test("live steering requires an atomic status check by Core rather than a stale state read", async () => {
  const f = fixture();
  await f.element("steer").onclick();
  assert.equal(f.calls.length, 1);
  assert.deepEqual(JSON.parse(JSON.stringify(f.calls[0])), {
    method: "task.continue",
    input: {
      id: "parent-1",
      text: "Correct right-side captures.",
      steerOnly: true,
    },
  });
});

test("rejected steering is never retried as a resume and leaves the draft intact", async () => {
  for (const [message, shown] of [
    ["任务已不在运行；未发送补充，也未重新排队", "未重新排队"],
    [
      "External execution accepts updates through its explicit run contract",
      "当前是外部执行阶段",
    ],
  ]) {
    const f = fixture(() => {
      throw Error(message);
    }, "draft");
    await f.element("steer").onclick();
    assert.equal(f.calls.length, 1);
    assert.equal(f.calls[0].input.steerOnly, true);
    assert.equal(f.element("goal").value, "draft");
    assert.ok(f.element("result").textContent.includes(shown));
  }
});

test("steering rejects empty text and remains a user-role control", async () => {
  const f = fixture(undefined, "  ");
  await f.element("steer").onclick();
  assert.equal(f.calls.length, 0);
  f.element("role").value = "executor";
  f.element("role").onchange();
  assert.equal(f.element("steer").disabled, true);
  f.element("role").value = "user";
  f.element("role").onchange();
  assert.equal(f.element("steer").disabled, false);
});
