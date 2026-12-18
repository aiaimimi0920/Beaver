import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { Report } from "../src/ui/music/quality-report";
import {
  bindingStudies,
  cueStudies,
  studyTake,
  transitionStudy,
} from "../src/ui/music/quality-study";
import { StudyPlayback, type StudyPlayer } from "../src/ui/music/StudyPlayback";
import { addMusicDraft } from "../src/ui/music/take-import";

const harbor = readFileSync("resources/music/harbor.bmus", "utf8");
const rain = readFileSync("resources/music/rain.bmus", "utf8");
const cue: Report["cues"][number] = {
  event: "arrival",
  grid: "bar",
  requestFrame: 66666,
  attackFrame: 106666,
  deltaPeak: 0,
  backingRms: 0.1,
  deltaRms: 0,
  responseFrame: null,
};
const row: Report["bindings"][number] = {
  signal: "quiet",
  state: "explore",
  section: null,
  scoreBar: 1,
  cue: null,
  intensity: [0, 100],
  target: "effects",
  deltaPeak: [0.05, 0],
  requestFrame: 101866,
  boundaryFrame: 106666,
  attackFrame: null,
};

test("cue comparison keeps the exact request, including the silent report and a rollover attack", () => {
  for (const [grid, attackFrame] of [
    ["now", 66666],
    ["beat", 80000],
    ["bar", 106666],
  ] as const) {
    const cases = cueStudies({ ...cue, grid, attackFrame });
    assert.deepEqual(
      cases.map((s) => s.frames),
      [attackFrame + 28800, attackFrame + 28800],
    );
    assert.deepEqual(cases[0]!.events, [[0, { state: "tension" }]]);
    assert.deepEqual(cases[1]!.events, [
      [0, { state: "tension" }],
      [66666, { trigger: "arrival" }],
    ]);
  }
});

test("binding reference != zero; the gain test pickup precedes the dispatch on the same frame", () => {
  const refs = [
    [0, { state: "tension" }],
    [101866, { trigger: "pickup" }],
  ];
  const studies = bindingStudies(row);
  assert.deepEqual(
    studies.map((s) => s.frames),
    [135466, 135466, 135466],
  );
  assert.deepEqual(studies[0]!.events, refs);
  for (const value of [0, 1]) {
    assert.deepEqual(studies[value + 1]!.events, [
      ...refs,
      [101866, { binding: { signal: "quiet", value } }],
    ]);
  }
  const jump = bindingStudies({
    ...row,
    state: "tension",
    section: "clouds",
    scoreBar: 4,
    cue: "arrival",
    attackFrame: 106666,
  });
  assert.deepEqual(jump[0]!.events, []);
  assert.deepEqual(jump[2]!.events, [
    [101866, { binding: { signal: "quiet", value: 1 } }],
  ]);
});

test("both transitions use absolute beat rounding and include the pickups before the downbeats", async () => {
  const study = transitionStudy({
    rate: 48000,
    bpm: 108,
    live: { frames: 320000 },
  } as Report);
  const source = harbor.replace(/\r?\n/g, "\r\n");
  const text = await studyTake(source, study);
  assert.deepEqual(JSON.parse(text), {
    format: "beaver.take/1",
    engine: "beaver.clock/1",
    models: "beaver.voices/1",
    rate: 48000,
    seed: 0,
    source,
    revision: createHash("sha256").update(source).digest("hex"),
    frames: 320000,
    events: [
      [101866, { state: "tension" }],
      [101866, { trigger: "pickup" }],
      [208533, { state: "explore" }],
      [208533, { trigger: "pickup" }],
    ],
  });
});

test("study embeds the exact frozen patch and compatible IDs, draft is separate from the score", async () => {
  const score = JSON.parse(rain);
  const study = cueStudies(cue)[1]!;
  const first = JSON.parse(await studyTake(rain, study));
  assert.equal(first.engine, "beaver.clock/1");
  assert.equal(first.seed, 2147);
  score.studio.instruments[0].model = "bowed";
  score.performance.bindings = [{ signal: "quiet", state: "explore" }];
  const bound = JSON.parse(await studyTake(JSON.stringify(score), study));
  assert.equal(bound.models, "beaver.voices/2");
  assert.equal(bound.engine, "beaver.clock/2");
  score.performance.mixer = {
    music: 100,
    ambience: 90,
    effects: 100,
    duck: 100,
    recover: 200,
  };
  const draft = JSON.stringify(score);
  const record = await studyTake(draft, study);
  assert.equal(JSON.parse(record).engine, "beaver.clock/3");
  assert.equal(JSON.parse(record).source, draft);
  const editor = addMusicDraft(
    {
      selected: "rain.bmus",
      read: null,
      documents: {
        "rain.bmus": {
          path: "rain.bmus",
          text: rain,
          revision: "a".repeat(64),
        },
      },
      drafts: { "rain.bmus": draft },
    },
    record,
    "review",
    "new",
  );
  assert.equal(editor.selected, "music/review-new.btake");
  assert.equal(editor.documents[editor.selected]!.revision, null);
  assert.equal(editor.drafts[editor.selected], record);
  assert.equal(editor.drafts["rain.bmus"], draft);
});

test("capture belongs only to a completed playback of this row in the editable view", () => {
  const choices = cueStudies(cue);
  const label = choices[1]!.label;
  const show = (status: StudyPlayer["status"], editable = true) =>
    renderToStaticMarkup(
      createElement(StudyPlayback, {
        choices,
        player: {
          enabled: true,
          play: async () => {},
          reset() {},
          status,
          capture: editable ? () => {} : undefined,
        },
      }),
    );
  const complete = { label, playing: false, record: "take" } as const;
  assert.match(show(complete), /复听结束.*另建质检演奏草稿/);
  assert.doesNotMatch(show(complete, false), /另建/);
  assert.doesNotMatch(show({ ...complete, label: "other" }), /另建/);
  assert.doesNotMatch(show({ label, playing: true }), /另建/);
  const failed = show({ label, playing: false, error: "失败" });
  assert.doesNotMatch(failed, /另建/);
  assert.match(failed, /role="alert".*失败/);
});
