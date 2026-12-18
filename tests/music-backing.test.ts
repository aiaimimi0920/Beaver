import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { BackingControls } from "../src/ui/music/BackingControls";
import {
  backingPanel,
  editBacking,
  fullBacking,
} from "../src/ui/music/backing-edits";
import type { Backing } from "../src/ui/music/performance-controls";
import { studyTake } from "../src/ui/music/quality-study";
import { cycleDrum, scoreGrid } from "../src/ui/music/score-grid";

const source = readFileSync("resources/music/rain.bmus", "utf8");
const levels: Backing = {
  explore: { pad: 0, bass: 0, pluck: 0 },
  tension: { pad: 35, bass: 85, pluck: 0, drums: 65 },
};
const custom = (backing: unknown) => {
  const data = JSON.parse(source);
  data.performance.backing = backing;
  return JSON.stringify(data);
};
const packet = (text: string) => new TextEncoder().encode(text).buffer;
const unexpected = async () => assert.fail("invalid operation reached host");

test("first backing declaration on bare v2 initializes only main and removal keeps the section", async () => {
  const data = JSON.parse(source);
  delete data.performance;
  const bare = JSON.stringify(data);
  assert.equal(backingPanel(bare)?.first, true);
  data.performance = {
    intensity: 100,
    sections: [{ name: "main", bars: 8 }],
    tracks: [],
    cues: [],
  };
  const neutral = JSON.stringify(data);
  data.performance.backing = levels;
  const result = await editBacking(bare, levels, async (text, edits) => {
    assert.equal(text, bare);
    assert.deepEqual(edits, [{ addBacking: levels }]);
    return packet(JSON.stringify(data));
  });
  assert.deepEqual(backingPanel(result)?.levels, levels);
  assert.equal(
    await editBacking(result, undefined, async (text, edits) => {
      assert.equal(text, result);
      assert.deepEqual(edits, [{ removeBacking: true }]);
      return packet(neutral);
    }),
    neutral,
  );
  await assert.rejects(editBacking(neutral, undefined, unexpected), /默认/);
});

test("editing exact levels retains the rest of the arrangement and the independent drum grid", async () => {
  const original = custom(levels);
  const next = structuredClone(levels);
  next.explore.pluck = 100;
  next.tension.drums = 0;
  const receipt = JSON.stringify(JSON.parse(custom(next)), null, 2).replaceAll(
    "\n",
    "\r\n",
  );
  const changed = await editBacking(original, next, async (_, edits) => {
    assert.deepEqual(edits, [
      { target: "/performance/backing/explore/pluck", value: 100 },
      { target: "/performance/backing/tension/drums", value: 0 },
    ]);
    return packet(receipt);
  });
  assert.equal(changed, receipt);
  assert.equal(scoreGrid(changed)?.bars.length, 8);
  const cycled = cycleDrum(changed, 1, 2);
  assert.notEqual(cycled, changed);
  assert.deepEqual(backingPanel(cycled)?.levels, next);
  await assert.rejects(editBacking(changed, next, unexpected), /没有变化/);
  await assert.rejects(
    editBacking(original, next, async () => packet(cycled)),
    /不符/,
  );
  await assert.rejects(
    editBacking(original, undefined, async () => new ArrayBuffer(0)),
    /回执/,
  );
});

test("reject invalid backing, including null instead of an explicit removal", async () => {
  for (const invalid of [
    null,
    {},
    { explore: levels.explore },
    { ...levels, explore: levels.tension },
    { ...levels, tension: levels.explore },
    ...[-1, 101, 1.5, null, "0"].map((drums) => ({
      ...levels,
      tension: { ...levels.tension, drums },
    })),
  ]) {
    assert.equal(backingPanel(custom(invalid)), undefined);
    await assert.rejects(
      editBacking(custom(levels), invalid as Backing, unexpected),
      /整数/,
    );
  }
  assert.equal(
    backingPanel(readFileSync("resources/music/harbor.bmus", "utf8")),
    undefined,
  );
  const data = JSON.parse(source);
  data.performance = null;
  assert.equal(backingPanel(JSON.stringify(data)), undefined);
});

test("study replays opt into voices/3 independently of the clock and bowed instruments", async () => {
  for (const text of [
    custom(levels),
    custom(fullBacking).replace('"string"', '"bowed"'),
  ]) {
    const study = JSON.parse(
      await studyTake(text, {
        label: "试奏",
        button: "听",
        frames: 48000,
        events: [],
      }),
    );
    assert.equal(study.models, "beaver.voices/3");
    assert.equal(study.source, text);
    assert.equal(study.engine, "beaver.clock/1");
  }
});

test("expose seven controls on a draft, keep revised score comparisons read-only", () => {
  const show = (text: string, editable: boolean) =>
    renderToStaticMarkup(
      createElement(BackingControls, {
        source: text,
        change: editable ? () => {} : undefined,
        stop: () => {},
        listen: () => {},
      }),
    );
  const saved = Object.getOwnPropertyDescriptor(globalThis, "window");
  try {
    assert.equal(show(source, true), "");
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: { beaver: { music: { edit: unexpected } } },
    });
    const draft = show(source, true);
    assert.match(draft, /静音探索伴奏/);
    assert.equal(draft.match(/type="range"/g)?.length, 7);
    assert.doesNotMatch(draft, /探索鼓组/);
    const savedScore = show(custom(levels), false);
    assert.match(savedScore, /试听紧张原编曲/);
    assert.doesNotMatch(
      savedScore,
      /恢复默认伴奏|应用伴奏到草稿|静音探索伴奏|预听紧张调整/,
    );
    assert.equal(savedScore.match(/disabled=""/g)?.length, 7);
  } finally {
    if (saved) Object.defineProperty(globalThis, "window", saved);
    else Reflect.deleteProperty(globalThis, "window");
  }
});
