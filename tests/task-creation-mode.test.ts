import assert from "node:assert/strict";
import test from "node:test";
import {
  applyTaskCreationPreset,
  taskExecutionForMode,
  type TaskCreationPreset,
} from "../src/ui/task-creation-mode";

const visual = { text: "生成视觉素材" };
const ordinary = { text: "添加小游戏" };
const review: TaskCreationPreset = { text: "只审查，不改文件", readOnly: true };
const presets = [visual, ordinary, review];

test("native score composition never inherits a Blender or read-only task", () => {
  const music = { text: "创作程序化配乐", nativeMusic: true } as const;
  for (const mode of ["review", "asset", "code"] as const) {
    const next = applyTaskCreationPreset(mode, "", music, presets);
    assert.deepEqual(next, { mode: "code", prompt: music.text });
    assert.deepEqual(taskExecutionForMode(next.mode, false), {
      capability: "code",
      decompose: false,
    });
  }
});

test("explicit read-only preset overrides asset mode and does not send asset or split flags as active", () => {
  const next = applyTaskCreationPreset("asset", visual.text, review, presets);
  assert.deepEqual(next, { mode: "review", prompt: review.text });
  for (const split of [false, true]) {
    const execution = taskExecutionForMode(next.mode, split);
    assert.deepEqual(execution, { capability: "review", decompose: false });
    assert.equal(Object.hasOwn(execution, "assetTask"), false);
  }
  assert.deepEqual(
    applyTaskCreationPreset("code", "  ", review, presets),
    next,
  );
});

test("a read-only preset keeps the exact handwritten goal or edited template", () => {
  for (const prompt of [
    "  请检查 🙂\r\n特殊用例  ",
    visual.text + "\n我的要求",
  ]) {
    assert.deepEqual(
      applyTaskCreationPreset("asset", prompt, review, presets),
      {
        mode: "review",
        prompt,
      },
    );
  }
});

test("ordinary presets and explicit work modes keep the existing capability and split policy", () => {
  assert.deepEqual(applyTaskCreationPreset("asset", "old", visual, presets), {
    mode: "asset",
    prompt: visual.text,
  });
  assert.deepEqual(
    applyTaskCreationPreset("review", "old", ordinary, presets),
    {
      mode: "code",
      prompt: ordinary.text,
    },
  );
  assert.deepEqual(taskExecutionForMode("asset", true), {
    capability: "code",
    decompose: false,
    assetTask: true,
  });
  assert.deepEqual(taskExecutionForMode("code", true), {
    capability: "code",
    decompose: true,
  });
  assert.deepEqual(taskExecutionForMode("code", false), {
    capability: "code",
    decompose: false,
  });
});
