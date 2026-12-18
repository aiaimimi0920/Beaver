import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  editInstrument,
  instrumentPanel,
  soloSource,
} from "../src/ui/music/instrument-edits";
import { editStudio } from "../src/ui/music/studio-controls";
import { StudioControls } from "../src/ui/music/StudioControls";

const source = readFileSync("resources/music/rain.bmus", "utf8");
const packet = (text: string) => new TextEncoder().encode(text).buffer;
const unexpected = async () =>
  assert.fail("invalid operation reached the host");
const split = { clone: "foot", slot: "cue:step" };

test("the four routing choices move only the selected use, then tuning changes only the copy", async () => {
  assert.deepEqual(
    instrumentPanel(source)
      ?.roles.filter((r) => r.voice === "silk")
      .map((r) => r.label),
    ["主奏", "附加轨 3", "音效 step"],
  );
  for (const slot of ["lead", "pickup", "track:2", "cue:step"]) {
    const from = slot === "pickup" ? "jade" : "silk";
    const score = JSON.parse(source);
    const bank = score.studio.instruments;
    bank.push({ ...bank[slot === "pickup" ? 1 : 0], id: "foot" });
    if (slot === "lead") score.lead = "foot";
    if (slot === "pickup") score.studio.pickup.instrument = "foot";
    if (slot === "track:2") score.performance.tracks[2].voice = "foot";
    if (slot === "cue:step") score.performance.cues[0].voice = "foot";
    const receipt = JSON.stringify(score, null, 2).replaceAll("\n", "\r\n");
    const result = await editInstrument(
      source,
      from,
      { ...split, slot },
      async (text, edits) => {
        assert.equal(text, source);
        assert.deepEqual(edits, [
          { cloneInstrument: { from, id: "foot" } },
          { assignVoice: { slot, from, to: "foot" } },
        ]);
        return packet(receipt);
      },
    );
    assert.deepEqual(result, { text: receipt, selected: "foot" });
    const tuned = editStudio(result.text, "decay", 160, 3);
    bank[3].decay = 160;
    assert.deepEqual(JSON.parse(tuned), score);
    await assert.rejects(
      editInstrument(tuned, "foot", { remove: true }, unexpected),
      /改派/,
    );
    if (slot === "lead") score.lead = from;
    if (slot === "pickup") score.studio.pickup.instrument = from;
    if (slot === "track:2") score.performance.tracks[2].voice = from;
    if (slot === "cue:step") score.performance.cues[0].voice = from;
    const restored = await editInstrument(
      tuned,
      "foot",
      { slot, to: from },
      async (_, edits) => {
        assert.deepEqual(edits, [
          { assignVoice: { slot, from: "foot", to: from } },
        ]);
        return packet(JSON.stringify(score));
      },
    );
    const removed = await editInstrument(
      restored.text,
      "foot",
      { remove: true },
      async (_, edits) => {
        assert.deepEqual(edits, [{ removeInstrument: "foot" }]);
        return packet(source);
      },
    );
    assert.deepEqual(removed, { text: source, selected: "silk" });
  }
});

test("a spare bowed instrument with explicit zero vibrato works without a performance", async () => {
  const score = JSON.parse(source);
  delete score.performance;
  const bank = score.studio.instruments;
  bank[0].model = "bowed";
  bank[0].vibrato = 0;
  const text = JSON.stringify(score);
  bank.push({ ...bank[0], id: "spare" });
  const copy = await editInstrument(
    text,
    "silk",
    { clone: "spare" },
    async (_, edits) => {
      assert.deepEqual(edits, [
        { cloneInstrument: { from: "silk", id: "spare" } },
      ]);
      return packet(JSON.stringify(score));
    },
  );
  assert.equal(copy.selected, "spare");
  assert.deepEqual(JSON.parse(copy.text), score);
  assert.equal(instrumentPanel(copy.text)?.roles.length, 2);
  while (bank.length < 12) bank.push({ ...bank[0], id: "voice" + bank.length });
  await assert.rejects(
    editInstrument(JSON.stringify(score), "silk", split, unexpected),
    /12/,
  );
  bank[9].id = "spare";
  assert.equal(instrumentPanel(JSON.stringify(score)), undefined);
});

test("refuse missing references, stale slots, invalid names and unintended edits in the reply", async () => {
  const invalid = JSON.parse(source);
  invalid.performance.tracks[2].voice = "missing";
  assert.equal(instrumentPanel(JSON.stringify(invalid)), undefined);
  invalid.performance = null;
  assert.equal(instrumentPanel(JSON.stringify(invalid)), undefined);
  for (const action of [
    { clone: "jade" },
    { clone: "" },
    { clone: "a".repeat(25) },
    { clone: "a/b" },
    { slot: "track:02", to: "mist" },
    { slot: "track:0", to: "jade" },
    { slot: "lead", to: "silk" },
    { slot: "lead", to: "unknown" },
    { slot: "cue:gone", clone: "spare" },
  ])
    await assert.rejects(editInstrument(source, "silk", action, unexpected));
  const score = JSON.parse(source);
  score.studio.instruments.push({ ...score.studio.instruments[0], id: "foot" });
  score.performance.cues[0].voice = "foot";
  const correct = JSON.stringify(score);
  score.bars[0].root = 1;
  for (const reply of [
    source,
    JSON.stringify(score),
    correct.replace('"lead":"silk"', '"lead":"foot"'),
    correct.replace('"pan":-12', '"pan":0,"pan":-12'),
  ]) {
    await assert.rejects(
      editInstrument(source, "silk", split, async () => packet(reply)),
    );
  }
});

test("solo uses a verified temporary pickup only and respects effects mute", async () => {
  assert.equal(await soloSource(source, "jade", unexpected), source);
  const moved = source.replace('"instrument": "jade"', '"instrument": "silk"');
  assert.equal(
    await soloSource(source, "silk", async (_, edits) => {
      assert.deepEqual(edits, [
        { assignVoice: { slot: "pickup", from: "jade", to: "silk" } },
      ]);
      return packet(moved);
    }),
    moved,
  );
  await assert.rejects(
    soloSource(source, "mist", async () => packet(moved)),
    /不符/,
  );
  const data = JSON.parse(source);
  data.performance.mixer = {
    music: 100,
    effects: 0,
    ambience: 100,
    duck: 20,
    recover: 300,
  };
  await assert.rejects(
    soloSource(JSON.stringify(data), "jade", unexpected),
    /静音/,
  );
});

test("read-only panels still identify shared voices but cannot issue mutations", () => {
  const show = (editable: boolean) =>
    renderToStaticMarkup(
      createElement(StudioControls, {
        source,
        solo: () => {},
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
    assert.doesNotMatch(show(true), /新乐器名|单独试听/);
    music.edit = unexpected;
    assert.match(show(false), /主奏、附加轨 3、音效 step/);
    assert.match(show(false), /单独试听 silk/);
    assert.doesNotMatch(show(false), /新乐器名|乐器用途|复制为备用/);
    assert.match(show(true), /新乐器名/);
  } finally {
    if (saved) Object.defineProperty(globalThis, "window", saved);
    else Reflect.deleteProperty(globalThis, "window");
  }
});
