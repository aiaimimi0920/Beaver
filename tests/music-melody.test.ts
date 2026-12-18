import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { editMelody, readMelody, type Edit } from "../src/ui/music/melody-grid";
import {
  compareMelody,
  keyName,
  pitchName,
  sounding,
  triad,
} from "../src/ui/music/melody-pitch";
import { MusicPreview } from "../src/ui/music/MusicPreview";
import { PitchRoll } from "../src/ui/music/PitchRoll";
import { compareDrums } from "../src/ui/music/task-comparison";

const harbor = readFileSync("resources/music/harbor.bmus", "utf8");
const rain = readFileSync("resources/music/rain.bmus", "utf8");

test("the v1 and v2 lead plays an octave above tonic, with diatonic chords across octaves", () => {
  const score = readMelody(harbor)!;
  assert.equal(keyName(score), "F 多利亚");
  assert.deepEqual(
    [0, 5, 7, 14].map((n) => pitchName(score, n)),
    ["F4", "D5", "F5", "F6"],
  );
  assert.deepEqual(triad(score, 6), { symbol: "D♯", tones: ["D♯", "G", "A♯"] });
  const c = { ...readMelody(rain)!, tonic: 48, scale: "major" as const };
  assert.equal(triad(c, 0).symbol, "C");
  assert.equal(triad(c, 6).symbol, "Bdim");
  assert.equal(pitchName(c, 6), "B4");
  const b = { ...c, tonic: 59, scale: "minor" as const };
  assert.equal(triad(b, 0).symbol, "Bm");
  assert.equal(pitchName(b, 1), "C♯5");
});

test("move, retune, resize, and reharmonize without reformatting other tokens", () => {
  const text = rain
    .replaceAll("\n", "\r\n")
    .replace("[8, 12, 4]", "[ 8,\t12,  4 ]");
  assert.match(text, /\[ 8,\t12,  4 \]/);
  assert.throws(
    () => editMelody(text, 5, { index: 2, replace: [9, 11, 4] }),
    /重叠/,
  );
  const changed = editMelody(text, 5, { index: 2, replace: [9, 11, 3] });
  assert.equal(changed, text.replace("[ 8,\t12,  4 ]", "[ 9,\t11,  3 ]"));
  assert.notEqual(changed, text);
  const chord = editMelody(changed, 5, { root: 6 });
  assert.equal(
    chord,
    changed.replace(
      '"root": 5, "melody": [[0, 9',
      '"root": 6, "melody": [[0, 9',
    ),
  );
  assert.equal(compareDrums(text, chord)!.cells, 0);
  assert.equal(
    editMelody(editMelody(chord, 5, { root: 5 }), 5, {
      index: 2,
      replace: [8, 12, 4],
    }),
    text,
  );
});

test("insert in a rest, move in sequence, remove first, middle, last and only note", () => {
  const source = JSON.parse(harbor);
  source.bars[0].melody = [];
  let text = JSON.stringify(source).replace('"melody":[]', '"melody":[  ]');
  const empty = text;
  for (const step of [15, 0, 6])
    text = editMelody(text, 0, { add: [step, 14, 1] });
  const notes = readMelody(text)!.bars[0]!.melody;
  assert.deepEqual(
    notes.map((n) => n[0]),
    [0, 6, 15],
  );
  assert.equal(sounding(notes, 14), -1);
  assert.equal(sounding(notes, 15), 2);
  const remove = (s: string, index: number) =>
    editMelody(s, 0, { index, replace: null });
  assert.equal(remove(remove(remove(text, 0), 0), 0), empty);
  assert.equal(remove(remove(remove(text, 1), 1), 0), empty);
  for (let i = 15; i >= 0; i--)
    text = editMelody(i === 15 ? empty : text, 0, { add: [i, 0, 1] });
  assert.equal(readMelody(text)!.bars[0]!.melody.length, 16);
});

test("never overwrite adjacent notes or guess between duplicate fields, even with escaped keys", () => {
  for (const edit of [
    { root: 7 },
    { add: [2, 1, 1] },
    { add: [15, 7, 2] },
    { index: -1, replace: null },
    { index: 0, replace: [0, 1, 0] },
    { index: 0, replace: [3, 2, 2] },
    { index: 0, replace: [0, 15, 2] },
    { index: 1, replace: [1, 7, 1] },
    { index: 0, replace: [0, 2.1, 1] },
    { index: 1, replace: [15, 2, 1] },
  ] satisfies Edit[])
    assert.throws(() => editMelody(harbor, 0, edit));
  const escaped = harbor.replace('"melody"', '"melo\\u0064y"');
  assert.equal(
    editMelody(escaped, 0, { index: 0, replace: [1, 3, 3] }),
    escaped.replace("[0, 4, 3]", "[1, 3, 3]"),
  );
  const duplicate = escaped.replace('"melo', '"melody":[], "melo');
  assert.throws(() => editMelody(duplicate, 0, { root: 1 }), /重复/);
  assert.throws(
    () => editMelody(harbor.padEnd(32768), 0, { add: [3, 3, 1] }),
    /32 KiB/,
  );
  for (const bad of [
    harbor.replace("[0, 4, 3]", "[0, 4, 5]"),
    harbor.slice(1),
    rain.repeat(40),
    "OggS",
  ])
    assert.equal(readMelody(bad), undefined);
});

test("task comparison distinguishes repeated attacks, pitch, rests and chord changes from layout and drums", () => {
  const a = readMelody(harbor)!;
  const b = structuredClone(a);
  b.bars[0]!.melody.splice(0, 1, [0, 4, 1], [1, 4, 2]);
  b.bars[1]!.melody.pop();
  b.bars[2]!.root = 0;
  b.bars[3]!.drums = ".".repeat(16);
  const diff = compareMelody(a, b)!;
  assert.deepEqual(diff[0]?.steps, [1, 2]);
  assert.deepEqual(diff[1]?.steps, [11, 12, 13, 14, 15]);
  assert.equal(diff[2]?.chord, "G♯ → Fm");
  assert.equal(diff[3]?.changed, false);
  assert.deepEqual(
    compareMelody(a, { ...a, tonic: 54 })![0]?.steps,
    [0, 1, 2, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15],
  );
  assert.equal(compareMelody(a, { ...b, bars: [] }), undefined);
});

test("read-only piano roll represents attacks and tails; review starts on the first non-drum edit", () => {
  const score = readMelody(harbor)!;
  const markup = renderToStaticMarkup(
    createElement(PitchRoll, { score, bar: 0, selected: -1 }),
  );
  assert.equal(markup.match(/disabled=""/g)?.length, 15 * 16);
  assert.equal(markup.match(/data-note="attack"/g)?.length, 4);
  assert.equal(markup.match(/data-note="hold"/g)?.length, 10);
  assert.equal(markup.match(/data-tail="true"/g)?.length, 4);
  const saved = Object.getOwnPropertyDescriptor(globalThis, "window");
  Object.defineProperty(globalThis, "window", {
    value: { beaver: { music: {} } },
    configurable: true,
  });
  try {
    const text = editMelody(harbor, 6, { root: 2 });
    const review = renderToStaticMarkup(
      createElement(MusicPreview, {
        text,
        baseline: harbor,
        taskReview: { drumBars: [] },
      }),
    );
    assert.match(review, /从第 7 小节试听/);
    assert.match(review, /旋律与和弦 · 第 7 小节 · G♯/);
    assert.match(review, /旋律或和弦有改动/);
    assert.doesNotMatch(review, /鼓点有改动/);
  } finally {
    if (saved) Object.defineProperty(globalThis, "window", saved);
    else Reflect.deleteProperty(globalThis, "window");
  }
});
