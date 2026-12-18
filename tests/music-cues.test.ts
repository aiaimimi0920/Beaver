import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { PerformanceControls } from "../src/ui/music/PerformanceControls";
import { cuePanel, editCue } from "../src/ui/music/cue-edits";
import { type Cue } from "../src/ui/music/performance-controls";

const source = readFileSync("resources/music/rain.bmus", "utf8");
const v1 = readFileSync("resources/music/harbor.bmus", "utf8");
const spark: Cue = {
  event: "spark",
  voice: "jade",
  grid: "now",
  degrees: [0, 2, 1],
  register: 1,
  gap: 35,
  level: 68,
};
const rule = { signal: "reward", cue: "spark" };
const pair = { add: spark, signal: rule.signal };
const packet = (text: string) => new TextEncoder().encode(text).buffer;
const unexpected = async () =>
  assert.fail("invalid request reached native edit");
function added() {
  const score = JSON.parse(source);
  score.performance.cues.push(spark);
  score.performance.bindings = [rule];
  return score;
}

test("v2 atomically adds a named effect and signal without reserializing the returned score", async () => {
  const score = added();
  score.performance.cues[3] = Object.fromEntries(
    Object.entries(spark).reverse(),
  );
  const receipt = JSON.stringify(score, null, 2).replaceAll("\n", "\r\n");
  const draft = await editCue(source, pair, async (text, edits) => {
    assert.equal(text, source);
    assert.deepEqual(edits, [{ addCue: spark }, { addBinding: rule }]);
    return packet(receipt);
  });
  assert.equal(draft, receipt);
  assert.deepEqual(cuePanel(draft)?.bindings, [rule]);
  assert.deepEqual(cuePanel(draft)?.cues[3], spark);
  await assert.rejects(editCue(draft, pair, unexpected), /音效名已存在/);
  await assert.rejects(
    editCue(draft, { ...pair, add: { ...spark, event: "other" } }, unexpected),
    /信号已存在/,
  );
});

test("first effect can initialize v2 but not null performance, malformed cues or a v1 score", async () => {
  const score = JSON.parse(source);
  score.performance = null;
  assert.equal(cuePanel(JSON.stringify(score)), undefined);
  delete score.performance;
  const before = JSON.stringify(score);
  assert.equal(cuePanel(before)?.first, true);
  score.performance = {
    sections: [{ name: "main", bars: 8 }],
    tracks: [],
    cues: [spark],
    intensity: 100,
  };
  const after = await editCue(
    before,
    { add: spark, signal: "" },
    async (_, edits) => {
      assert.deepEqual(edits, [{ addCue: spark }]);
      return packet(JSON.stringify(score));
    },
  );
  assert.equal(cuePanel(after)?.first, false);
  assert.equal(cuePanel(v1), undefined);
  await assert.rejects(editCue(v1, pair, unexpected), /v2/);
  for (const invalid of [
    { event: "pickup" },
    { event: "" },
    { gap: 121 },
    { level: 0 },
    { register: -1 },
    { degrees: [0, 1, 3] },
    { grid: "never" },
    { recording: "sound.ogg" },
  ]) {
    score.performance.cues = [{ ...spark, ...invalid }];
    assert.equal(cuePanel(JSON.stringify(score)), undefined);
    await assert.rejects(
      editCue(source, { ...pair, add: score.performance.cues[0] }, unexpected),
      /音效参数/,
    );
  }
});

test("edit only changed parameters; preserve other cues, binding and melody", async () => {
  const score = added();
  const text = JSON.stringify(score);
  const update: Cue = {
    ...spark,
    grid: "bar",
    voice: "silk",
    degrees: [1, 2, 0],
  };
  score.performance.cues[3] = update;
  const draft = await editCue(text, { update }, async (_, edits) => {
    assert.deepEqual(edits, [
      { target: "/performance/cues/3/voice", value: "silk" },
      { target: "/performance/cues/3/grid", value: "bar" },
      { target: "/performance/cues/3/degrees", value: [1, 2, 0] },
    ]);
    return packet(JSON.stringify(score));
  });
  assert.deepEqual(JSON.parse(draft), score);
  await assert.rejects(editCue(draft, { update }, unexpected), /没有变化/);
});

test("never silently remove a gameplay rule; only explicitly named pure references may be removed together", async () => {
  const score = added();
  const before = JSON.stringify(score);
  const remove = { remove: "spark", signals: ["reward"] };
  await assert.rejects(
    editCue(before, { ...remove, signals: [] }, unexpected),
    /reward/,
  );
  for (const extra of [
    { range: [0, 90] },
    { section: "porch" },
    { state: "tension" },
  ]) {
    score.performance.bindings = [{ ...rule, ...extra }];
    await assert.rejects(
      editCue(JSON.stringify(score), remove, unexpected),
      /reward/,
    );
  }
  score.performance.bindings = [];
  score.performance.cues.pop();
  await editCue(before, remove, async (_, edits) => {
    assert.deepEqual(edits, [
      { removeBinding: "reward" },
      { removeCue: "spark" },
    ]);
    return packet(JSON.stringify(score));
  });
  score.performance.cues.splice(1, 1);
  delete score.performance.bindings;
  await editCue(source, { remove: "combo", signals: [] }, async (_, edits) => {
    assert.deepEqual(edits, [{ removeCue: "combo" }]);
    return packet(JSON.stringify(score));
  });
});

test("reject stale, malformed, forged and duplicate-key replies", async () => {
  const score = added();
  const text = JSON.stringify(score);
  score.bars[1].root = 3;
  for (const value of [
    text,
    new ArrayBuffer(0),
    new ArrayBuffer(32769),
    new Uint8Array([255]).buffer,
    packet(source),
    packet(String.fromCharCode(0xfeff) + text),
    packet(JSON.stringify(score)),
    packet(text.replace('"gap":35', '"gap":99,"gap":35')),
    packet(text.replace('"signal":"reward"', '"signal":"prize"')),
  ])
    await assert.rejects(editCue(source, pair, async () => value));
});

test("no write entry on read-only comparisons, v1 or hosts without the edit bridge", () => {
  const show = (text: string, editable = true) =>
    renderToStaticMarkup(
      createElement(PerformanceControls, {
        source: text,
        bar: 0,
        change: editable ? () => {} : undefined,
      }),
    );
  const saved = Object.getOwnPropertyDescriptor(globalThis, "window");
  try {
    const music: { edit?: typeof unexpected } = {};
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: { beaver: { music } },
    });
    assert.doesNotMatch(show(source), /音效设计/);
    music.edit = unexpected;
    assert.doesNotMatch(show(v1), /音效设计/);
    assert.doesNotMatch(show(source, false), /音效设计/);
    assert.match(show(source), /编辑音效 step/);
    const score = JSON.parse(source);
    delete score.performance;
    assert.match(show(JSON.stringify(score)), /添加音效/);
  } finally {
    if (saved) Object.defineProperty(globalThis, "window", saved);
    else Reflect.deleteProperty(globalThis, "window");
  }
});
