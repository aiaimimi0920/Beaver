import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { TrackControls } from "../src/ui/music/TrackControls";
import { TrackForm } from "../src/ui/music/TrackForm";
import {
  editTrack,
  omitTrack,
  trackPanel,
  trackPreview,
  shiftedVariations,
} from "../src/ui/music/track-edits";
import type { Track } from "../src/ui/music/performance-controls";

const source = readFileSync("resources/music/rain.bmus", "utf8");
const row: Track = {
  voice: "jade",
  section: "clouds",
  layer: "tension",
  variation: "fixed",
  pulses: 4,
  rotation: 2,
  length: 2,
  degrees: [0, 2, 1, 2],
  register: 1,
  level: 44,
};
const packet = (text: string) => new TextEncoder().encode(text).buffer;
const unexpected = async () =>
  assert.fail("invalid operation reached the host");

test("append a layer, edit only its rhythm and degrees, remove using original position and content", async () => {
  const data = JSON.parse(source);
  data.performance.tracks.push(row);
  const receipt = JSON.stringify(data, null, 2).replaceAll("\n", "\r\n");
  const added = await editTrack(source, { add: row }, async (text, edits) => {
    assert.equal(text, source);
    assert.deepEqual(edits, [{ addTrack: row }]);
    return packet(receipt);
  });
  assert.equal(added, receipt);
  const update = {
    ...row,
    pulses: 7,
    degrees: Array.from({ length: 16 }, (_, i) => i % 3),
  };
  data.performance.tracks[3] = update;
  const modified = await editTrack(
    added,
    { index: 3, update },
    async (_, edits) => {
      assert.deepEqual(edits, [
        { target: "/performance/tracks/3/pulses", value: 7 },
        { target: "/performance/tracks/3/degrees", value: update.degrees },
      ]);
      return packet(JSON.stringify(data));
    },
  );
  await assert.rejects(
    editTrack(modified, { index: 3, update }, unexpected),
    /没有变化/,
  );
  const original = await editTrack(
    modified,
    { index: 3, remove: true, allowReseed: false },
    async (_, edits) => {
      assert.deepEqual(edits, [
        { removeTrack: { index: 3, expected: update, allowReseed: false } },
      ]);
      return packet(source);
    },
  );
  assert.equal(original, source);
});

test("first layer initializes only a neutral main section and leaves the original bars intact", async () => {
  const data = JSON.parse(source);
  delete data.performance;
  const text = JSON.stringify(data);
  const add = { ...row, section: "main" };
  data.performance = {
    intensity: 100,
    sections: [{ name: "main", bars: 8 }],
    tracks: [add],
    cues: [],
  };
  const draft = await editTrack(text, { add }, async () =>
    packet(JSON.stringify(data)),
  );
  assert.deepEqual(trackPanel(draft)?.timeline, Array(8).fill("main"));
  await assert.rejects(editTrack(text, { add: row }, unexpected));
  assert.equal(
    trackPanel(readFileSync("resources/music/harbor.bmus", "utf8")),
    undefined,
  );
  data.performance = null;
  assert.equal(trackPanel(JSON.stringify(data)), undefined);
});

test("seeded and continuous tracks after a removal require explicit confirmation", async () => {
  const panel = trackPanel(source)!;
  assert.deepEqual(shiftedVariations(panel.tracks, 0), [2, 3]);
  const op = { index: 0, remove: true, allowReseed: false } as const;
  await assert.rejects(editTrack(source, op, unexpected), /种子/);
  await assert.rejects(editTrack(source, { ...op, index: 4 }, unexpected));
  const data = JSON.parse(source);
  const expected = data.performance.tracks.shift();
  await editTrack(source, { ...op, allowReseed: true }, async (_, edits) => {
    assert.deepEqual(edits, [
      { removeTrack: { index: 0, expected, allowReseed: true } },
    ]);
    return packet(JSON.stringify(data));
  });
});

test("comparison selects an active section and arrangement, without deleting or reseeding tracks", async () => {
  const panel = trackPanel(source)!;
  assert.deepEqual(trackPreview(panel, 1, 7, "tension"), {
    bar: 2,
    mode: "explore",
  });
  assert.deepEqual(trackPreview(panel, 1, 3, "tension"), {
    bar: 3,
    mode: "explore",
  });
  assert.deepEqual(trackPreview(panel, 2, 7, "explore"), {
    bar: 7,
    mode: "tension",
  });
  assert.deepEqual(trackPreview(panel, 0, 6, "tension"), {
    bar: 6,
    mode: "tension",
  });
  const data = JSON.parse(source);
  data.performance.tracks[0].layer = "explore";
  const result = await omitTrack(source, 0, "tension", async (_, edits) => {
    assert.deepEqual(edits, [
      { target: "/performance/tracks/0/layer", value: "explore" },
    ]);
    return packet(JSON.stringify(data));
  });
  assert.deepEqual(JSON.parse(result), data);
  assert.throws(() => omitTrack(source, 1, "tension", unexpected));
  data.performance.intensity = 0;
  assert.equal(
    trackPreview(trackPanel(JSON.stringify(data))!, 0, 0, "explore"),
    undefined,
  );
  data.performance.intensity = 90;
  data.performance.mixer = {
    music: 0,
    ambience: 100,
    effects: 100,
    duck: 20,
    recover: 300,
  };
  assert.equal(
    trackPreview(trackPanel(JSON.stringify(data))!, 2, 1, "tension"),
    undefined,
  );
});

test("reject ambiguous sections, over-budget tracks and forged unrelated edits", async () => {
  for (const diff of [
    { section: "unknown" },
    { voice: "missing" },
    { pulses: 0 },
    { pulses: 11, length: 3 },
    { degrees: [] },
    { degrees: Array(17).fill(1) },
    { level: 0 },
    { register: 3 },
    { sample: "loop.ogg" },
  ])
    await assert.rejects(
      editTrack(source, { add: { ...row, ...diff } }, unexpected),
    );
  const data = JSON.parse(source);
  data.performance.tracks.push(row);
  data.bars[3].root = 1;
  await assert.rejects(
    editTrack(source, { add: row }, async () => packet(JSON.stringify(data))),
    /不符/,
  );
  data.performance.tracks.push(row, row);
  await assert.rejects(
    editTrack(JSON.stringify(data), { add: row }, unexpected),
    /6/,
  );
  for (const name of ["all", "clouds"]) {
    data.performance.sections[0].name = name;
    assert.equal(trackPanel(JSON.stringify(data)), undefined);
  }
});

test("comparison stays available read-only but structural editing is draft-only", () => {
  const show = (editable: boolean) =>
    renderToStaticMarkup(
      createElement(TrackControls, {
        source,
        mode: "explore",
        bar: 1,
        change: editable ? () => {} : undefined,
        listen: () => {},
      }),
    );
  const saved = Object.getOwnPropertyDescriptor(globalThis, "window");
  try {
    const music: { edit?: typeof unexpected } = {};
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: { beaver: { music } },
    });
    assert.equal(show(true), "");
    music.edit = unexpected;
    assert.match(show(false), /试听不含第 3 轨/);
    assert.doesNotMatch(show(false), /添加附加轨|编辑附加轨/);
    assert.match(show(true), /添加附加轨/);
    const form = renderToStaticMarkup(
      createElement(TrackForm, {
        source,
        panel: trackPanel(source)!,
        index: 0,
        change: () => {},
        cancel: () => {},
      }),
    );
    assert.match(form, /后续第 2、3 轨的变奏种子/);
    assert.match(form, /disabled="">移除附加轨 1/);
  } finally {
    if (saved) Object.defineProperty(globalThis, "window", saved);
    else Reflect.deleteProperty(globalThis, "window");
  }
});
