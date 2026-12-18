import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { StrikePad } from "../src/ui/music/StrikePad";
import { cuePanel, editCue } from "../src/ui/music/cue-edits";
import {
  instrumentPanel,
  editInstrument,
} from "../src/ui/music/instrument-edits";
import {
  performanceControls,
  type Impact,
} from "../src/ui/music/performance-controls";
import { studyTake } from "../src/ui/music/quality-study";
import { compareTake, voiceVersion } from "../src/ui/music/take-comparison";
import { editStudio } from "../src/ui/music/studio-controls";

const rain = JSON.parse(readFileSync("resources/music/rain.bmus", "utf8"));
rain.performance.bindings = [{ signal: "tap", cue: "step", section: "clouds" }];
const base = JSON.stringify(rain);
const contact: Impact = {
  event: "step",
  grid: "now",
  impact: "wood",
  hz: 420,
  hardness: 65,
  position: 23,
  decay: 115,
  pan: 0,
  level: 52,
};
const packet = (text: string) => new TextEncoder().encode(text).buffer;
const unexpected = async () => assert.fail("unexpected edit");

function withHit(row: unknown = contact) {
  const raw = JSON.parse(base);
  raw.performance.cues[0] = row;
  return JSON.stringify(raw);
}

test("switch only one bound event to a contact, retune and switch back without a ghost role", async () => {
  const hit = await editCue(
    base,
    { update: contact },
    async (source, edits) => {
      assert.equal(base, source);
      assert.deepEqual(edits, [{ replaceCue: contact }]);
      return packet(withHit());
    },
  );
  assert.deepEqual(cuePanel(hit)?.bindings, rain.performance.bindings);
  const panel = instrumentPanel(hit)!;
  assert.ok(panel.roles.some((r) => r.slot === "cue:combo"));
  assert.ok(!panel.roles.some((r) => r.slot === "cue:step"));
  await assert.rejects(
    editInstrument(hit, "silk", { slot: "cue:step", to: "jade" }, unexpected),
    /用途/,
  );
  const changed = { ...contact, impact: "metal" as const, hz: 1450 };
  const next = await editCue(hit, { update: changed }, async (_, edits) => {
    assert.deepEqual(edits, [
      { target: "/performance/cues/0/impact", value: "metal" },
      { target: "/performance/cues/0/hz", value: 1450 },
    ]);
    return packet(withHit(changed));
  });
  assert.equal(
    await editCue(next, { update: changed }, unexpected, true),
    next,
  );
  await assert.rejects(
    editCue(next, { update: changed }, unexpected),
    /没有变化/,
  );
  const gesture = rain.performance.cues[0];
  const restored = await editCue(
    next,
    { update: gesture },
    async (_, edits) => {
      assert.deepEqual(edits, [{ replaceCue: gesture }]);
      return packet(base);
    },
  );
  assert.equal(restored, base);
  assert.ok(
    instrumentPanel(restored)?.roles.some((r) => r.slot === "cue:step"),
  );
});

test("strict disjoint shape, range checks and response comparison guard contact drafts", async () => {
  for (const change of [
    { impact: null },
    { impact: "stone" },
    { voice: "jade" },
    { degrees: [1, 1, 2] },
    { gap: 0 },
    { register: 1 },
    { hz: 79 },
    { hz: 2401 },
    { hardness: 101 },
    { position: 0 },
    { decay: 501 },
    { decay: 14 },
    { pan: -101 },
    { audio: "tap.ogg" },
  ]) {
    const bad = { ...contact, ...change };
    const broken = withHit(bad);
    assert.equal(performanceControls(broken), undefined);
    await assert.rejects(
      editCue(
        base,
        { update: JSON.parse(broken).performance.cues[0] },
        unexpected,
      ),
    );
  }
  const forged = JSON.parse(withHit());
  forged.performance.bindings = [];
  await assert.rejects(
    editCue(base, { update: contact }, async () =>
      packet(JSON.stringify(forged)),
    ),
    /不符/,
  );
  const muted = JSON.parse(withHit());
  muted.performance.mixer = {
    music: 80,
    effects: 0,
    ambience: 0,
    duck: 30,
    recover: 200,
  };
  await assert.rejects(
    editCue(JSON.stringify(muted), { update: contact }, unexpected, true),
    /静音/,
  );
});

test("adding a contact and signal is atomic; quality take selects voices/4, not the backing or bow version", async () => {
  const added = {
    ...contact,
    event: "cup",
    impact: "ceramic" as const,
    grid: "beat" as const,
  };
  const rule = { cue: "cup", signal: "serve" };
  const raw = JSON.parse(base);
  raw.performance.cues.push(added);
  raw.performance.bindings.push(rule);
  raw.studio.instruments[0].model = "bowed";
  const original = JSON.parse(base);
  original.studio = raw.studio;
  raw.performance.backing = original.performance.backing = {
    explore: { pad: 0, bass: 0, pluck: 0 },
    tension: { pad: 0, bass: 0, pluck: 0, drums: 50 },
  };
  assert.equal(voiceVersion(original), "beaver.voices/3");
  const next = await editCue(
    JSON.stringify(original),
    { add: added, signal: "serve" },
    async (_, edits) => {
      assert.deepEqual(edits, [{ addCue: added }, { addBinding: rule }]);
      return packet(JSON.stringify(raw));
    },
  );
  const study = JSON.parse(
    await studyTake(next, {
      label: "serve",
      button: "1",
      frames: 80000,
      events: [[512, { binding: { signal: "serve", value: 1 } }]],
    }),
  );
  assert.equal(study.models, "beaver.voices/4");
  assert.equal(study.engine, "beaver.clock/2");
  assert.equal(study.source, next);
});
test("shared control names stay local even when contacts precede the instrument list", () => {
  const raw = JSON.parse(withHit());
  const text = JSON.stringify({ performance: raw.performance, ...raw });
  let tuned = text;
  for (const [key, value] of [
    ["pan", -45],
    ["position", 40],
    ["decay", 300],
  ] as const) {
    tuned = editStudio(tuned, key, value, 1);
    raw.studio.instruments[1][key] = value;
  }
  assert.deepEqual(JSON.parse(tuned), raw);
});

test("only impact cues expose strike controls and old and new clocks follow the actual events", async () => {
  const panel = (text: string) =>
    renderToStaticMarkup(
      createElement(StrikePad, {
        cues: performanceControls(text)!.cues,
        ready: true,
        send: () => assert.fail(),
      }),
    );
  assert.equal(panel(base), "");
  assert.match(panel(withHit()), /敲击力度.*声像偏移.*敲击 step · 木块 · 即时/);
  assert.doesNotMatch(panel(withHit()), /combo|arrival/);
  const source = withHit();
  const candidate = withHit({ ...contact, pan: -20 });
  const strike = { event: "step", force: 0.5, pan: 0.2 };
  const record = (text: string) =>
    studyTake(text, {
      label: "敲击",
      button: "测试",
      frames: 72000,
      events: [
        [2048, { strike }],
        [2048, { strike: { ...strike, pan: -1 } }],
      ],
    });
  const raw = await record(source);
  const revised = JSON.parse(await record(candidate));
  assert.equal(revised.engine, "beaver.clock/4");
  assert.equal(revised.models, "beaver.voices/4");
  const compare = (response: unknown) =>
    compareTake(raw, candidate, {
      rescore: async () => packet(JSON.stringify(response)),
      session: async (r) =>
        r.op === "open" ? new Uint32Array([1]).buffer : new ArrayBuffer(0),
    });
  revised.events[0][1].strike = { pan: 0.2, force: 0.5, event: "step" };
  assert.equal((await compare(revised)).events, 2);
  await assert.rejects(
    compare({ ...revised, engine: "beaver.clock/2" }),
    /不符/,
  );
  await assert.rejects(
    compare({ ...revised, events: [...revised.events].reverse() }),
    /不符/,
  );
  revised.events[0][1].strike.force = 0.7;
  await assert.rejects(compare(revised), /不符/);
});
