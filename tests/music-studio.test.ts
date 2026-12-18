import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { StudioControls } from "../src/ui/music/StudioControls";
import { nightbarMusic } from "../scripts/lib/nightbar-music";
import { studioControls, editStudio } from "../src/ui/music/studio-controls";
import { cycleDrum, scoreGrid } from "../src/ui/music/score-grid";
import {
  performanceControls,
  editPerformance,
  editBinding,
  editMixer,
  type Binding,
} from "../src/ui/music/performance-controls";
const text = readFileSync("resources/music/rain.bmus", "utf8");

test("nightbar adapts Rain without changing its theme and keeps feedback independent", async () => {
  const score = await nightbarMusic();
  const original = JSON.parse(text);
  const copy = JSON.parse(score);
  delete copy.performance.bindings;
  delete copy.performance.mixer;
  assert.deepEqual(copy, original);
  const controls = performanceControls(score);
  assert(controls?.mixer);
  const rules = controls.bindings;
  for (const signal of ["mistake", "satisfied", "customer", "dawn"]) {
    const change = rules.find((b) => b.signal === signal);
    assert(change?.state);
    assert.equal(
      change.cue,
      undefined,
      "a full cue pool must not block a transition",
    );
  }
  const index = rules.findIndex((b) => b.signal === "pour");
  assert.equal(rules[index]?.cue, "pickup");
  const updated = { signal: "pour", cue: "step" };
  const edited = editBinding(score, index, updated);
  const expected = JSON.parse(score);
  expected.performance.bindings[index] = updated;
  assert.deepEqual(JSON.parse(edited), expected);
});

test("mixer editing is opt-in, byte-local, and protects fader bindings", () => {
  const original = text.replaceAll("\n", "\r\n");
  const enabled = editMixer(original, "enable");
  const custom = editMixer(enabled, { key: "ambience", value: 0 });
  assert.equal(custom, enabled.replace('"ambience":100', '"ambience":0'));
  assert.equal(editMixer(custom, "disable"), original);
  const bound: Binding = {
    signal: "shelter",
    range: [100, 5],
    target: "ambience",
  };
  const result = editBinding(custom, 0, bound);
  assert.deepEqual(performanceControls(result)?.bindings, [bound]);
  assert.equal(
    editMixer(result, { key: "duck", value: 60 }),
    result.replace('"duck":30', '"duck":60'),
  );
  assert.throws(() => editMixer(result, "disable"), /绑定/);
  assert.throws(() => editBinding(original, 0, bound));
  assert.throws(() =>
    editBinding(custom, 0, { signal: "bad", target: "music", cue: "pickup" }),
  );
  assert.throws(() => editMixer(result, { key: "recover", value: 49 }));
  assert.throws(() => editMixer(result, { key: "effects", value: 101 }));
  assert.throws(() =>
    editMixer(custom.replace('"mixer":', '"mixer":{},"mixer":'), "disable"),
  );
  const parsed = JSON.parse(custom);
  const { mixer, ...rest } = parsed.performance;
  const last = JSON.stringify({ ...parsed, performance: { ...rest, mixer } });
  assert.equal(
    editMixer(last, "disable"),
    JSON.stringify(JSON.parse(original)),
  );
});

test("add, revise and remove game bindings without rewriting the existing performance", () => {
  const danger: Binding = {
    signal: "danger",
    section: "clouds",
    state: "tension",
    range: [20, 100],
    cue: "combo",
  };
  const safe: Binding = { signal: "safe", state: "explore", cue: "pickup" };
  const health: Binding = { signal: "health", range: [100, 0] };
  const original = text.replaceAll("\n", "\r\n");
  const first = editBinding(original, 0, danger);
  assert.equal(
    first.replace('"bindings":[' + JSON.stringify(danger) + "],", ""),
    original,
  );
  const all = editBinding(editBinding(first, 1, safe), 2, health);
  assert.deepEqual(performanceControls(all)?.bindings, [danger, safe, health]);
  assert.equal(
    editBinding(all, 2, { ...health, range: [80, 0] }),
    all.replace("[100,0]", "[80,0]"),
  );
  assert.equal(
    editPerformance(all, "intensity", 11),
    all.replace('"intensity": 62', '"intensity": 11'),
  );
  const compact = editBinding(editBinding(all, 1), 1);
  assert.equal(compact, first);
  assert.deepEqual(performanceControls(editBinding(all, 0))?.bindings, [
    safe,
    health,
  ]);
  assert.deepEqual(performanceControls(editBinding(first, 0))?.bindings, []);
  assert.throws(() => editBinding(first, 1, danger));
  assert.throws(() => editBinding(first, 0, { signal: "empty" }));
  assert.throws(() => editBinding(first, 0, { ...danger, cue: "missing" }));
  assert.throws(() => editBinding(first, 0, { ...danger, section: "all" }));
  assert.throws(() => editBinding(first, 0, { ...danger, range: [-1, 70] }));
  assert.throws(() =>
    editBinding(
      first.replace('"signal":', '"signal":"old","signal":'),
      0,
      safe,
    ),
  );
  assert.throws(() =>
    editBinding(
      first.replace('"bindings":', '"bindings":[],"bindings":'),
      0,
      safe,
    ),
  );
});

test("changing a layer or cue only touches its scalar and preserves the exact score", () => {
  assert.deepEqual(performanceControls(text)?.timeline, [
    "porch",
    "porch",
    "courtyard",
    "courtyard",
    "clouds",
    "clouds",
    "clouds",
    "clouds",
  ]);
  assert.equal(
    editPerformance(text, "grid", "now", 2),
    text.replace('"grid": "bar"', '"grid": "now"'),
  );
  assert.equal(
    editPerformance(text, "variation", "stream", 1),
    text.replace('"seeded"', '"stream"'),
  );
  assert.equal(
    editPerformance(text, "rotation", 0, 1),
    text.replace('"rotation": 3', '"rotation": 0'),
  );
  assert.equal(
    editPerformance(text, "intensity", 0),
    text.replace('"intensity": 62', '"intensity": 0'),
  );
  assert.throws(() => editPerformance(text, "intensity", 101));
  assert.throws(() => editPerformance(text, "grid", "early", 0));
  assert.throws(() => editPerformance(text, "layer", "both", 4));
  assert.throws(() =>
    editPerformance(
      text.replace('"grid": "bar"', '"grid": "now", "grid": "bar"'),
      "grid",
      "beat",
      2,
    ),
  );
  assert.equal(
    performanceControls(text.replace('"bars": 2', '"bars": 1')),
    undefined,
  );
});

test("studio edits touch one scalar without reserializing other patches or the theme", () => {
  assert.equal(studioControls(text)?.studio.instruments.length, 3);
  assert.equal(
    editStudio(text, "brightness", 38, 1),
    text.replace('"brightness": 95', '"brightness": 38'),
  );
  assert.equal(
    editStudio(text, "instrument", "mist"),
    text.replace('"instrument": "jade"', '"instrument": "mist"'),
  );
  assert.equal(
    editStudio(text, "pan", 25),
    text.replace('"pan": -12', '"pan": 25'),
  );
  assert.equal(
    editStudio(text, "rain", 0),
    text.replace('"rain": 22', '"rain": 0'),
  );
  assert.equal(
    editStudio(text, "mix", 10),
    text.replace('"mix": 48', '"mix": 10'),
  );
  assert.equal(scoreGrid(text)?.bars.length, 8);
  assert.equal(studioControls(cycleDrum(text, 3, 7))?.lead, "silk");
  assert.deepEqual(
    JSON.parse(cycleDrum(text, 3, 7)).studio,
    JSON.parse(text).studio,
  );
});

test("studio controls decline ambiguous or damaged drafts", () => {
  assert.equal(studioControls(text.slice(0, -5)), undefined);
  assert.equal(
    studioControls(readFileSync("resources/music/harbor.bmus", "utf8")),
    undefined,
  );
  assert.throws(() => editStudio(text, "attack", 4, 9));
  assert.throws(() => editStudio(text, "attack", NaN));
  assert.throws(() =>
    editStudio(
      text.replace('"attack": 4', '"attack": 5, "attack": 4'),
      "attack",
      34,
    ),
  );
});

test("bow vibrato only changes the selected patch and can be removed without reformatting the score", () => {
  const first = editStudio(text, "model", "bowed");
  assert.equal(first, text.replace('"string"', '"bowed"'));
  const withBow = editStudio(first, "model", "bowed", 2);
  assert.equal(withBow, first.replace('"fm"', '"bowed"'));
  const last = editStudio(withBow, "vibrato", 0, 2);
  assert.equal(last, withBow.replace('"pan": 12', '"pan": 12, "vibrato": 0'));
  const both = editStudio(last, "vibrato", 18, 0);
  assert.equal(
    editStudio(both, "vibrato", 40, 2),
    both.replace('"vibrato": 0', '"vibrato": 40'),
  );
  assert.equal(
    editStudio(editStudio(both, "model", "string"), "model", "fm", 2),
    text,
  );
  const leading = first.replace('"id": "silk"', '"vibrato": 22, "id": "silk"');
  assert.equal(editStudio(leading, "model", "string"), text);
  assert.throws(
    () =>
      editStudio(
        leading.replace('"id": "silk"', '"vibrato": 2, "id": "silk"'),
        "vibrato",
        8,
      ),
    /重复/,
  );
  assert.throws(() => editStudio(text, "vibrato", 7, 1), /弓弦/);
  for (const value of [-1, 41, 0.5, "8"])
    assert.throws(() => editStudio(first, "vibrato", value));
  assert.equal(
    studioControls(first.replace('"bowed"', '"samples"')),
    undefined,
  );
  assert.equal(studioControls(leading.replace('"bowed"', '"fm"')), undefined);
  const ui = renderToStaticMarkup(
    createElement(StudioControls, { source: first }),
  );
  assert.match(ui, /弓弦/);
  assert.match(ui, /揉弦深度.*18 音分/);
  assert.match(ui, /aria-label="揉弦深度"[^>]+disabled/);
});
