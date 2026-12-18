import assert from "node:assert/strict";
import test from "node:test";
import {
  db,
  readQuality,
  readTakeQuality,
} from "../src/ui/music/quality-report";

test("quality reports require a complete matching timeline and finite stereo levels", () => {
  const source = JSON.stringify({ bpm: 108, bars: [{}] });
  const channel = {
    peak: 0.1,
    rms: 0.02,
    bandRms: [0.02, 0.01, 0.001],
    dc: 0,
    clipped: 0,
  };
  const pass = {
    frames: 106666,
    left: channel,
    right: channel,
    lufs: -20,
    boundaryBar: 1,
    boundaryDelta: 0,
    loopDelta: 0,
    quietMs: 3,
  };
  const pickup = {
    event: "pickup",
    grid: "now",
    requestFrame: 66666,
    attackFrame: 66666,
    responseFrame: 66669,
    deltaRms: 0.012,
    backingRms: 0.025,
    deltaPeak: 0.08,
  };
  const data = {
    rate: 48000,
    bpm: 108,
    bars: 1,
    explore: pass,
    tension: pass,
    live: { ...pass, frames: 320000, loopDelta: null },
    cues: [pickup],
    bindings: [],
    warnings: [],
  };
  assert.deepEqual(readQuality(data, source), data);
  assert.equal(db(channel.peak), "-20.0");
  assert.equal(db(0), "−∞");
  for (const bad of [
    { rate: 44100 },
    { live: pass },
    { tension: { ...pass, frames: 1 } },
    { explore: { ...pass, left: { ...channel, rms: NaN } } },
    { explore: { ...pass, loopDelta: null } },
    { live: { ...data.live, boundaryBar: 4 } },
    { cues: [] },
    { cues: [{ ...pickup, responseFrame: null }] },
    { cues: [{ ...pickup, responseFrame: 66665 }] },
    { cues: [{ ...pickup, attackFrame: 80000 }] },
    { cues: [{ ...pickup, event: "step" }] },
    { cues: [{ ...pickup, deltaPeak: Infinity }] },
    { warnings: [null] },
  ])
    assert.throws(() => readQuality({ ...data, ...bad }, source), /质检报告/);
  assert.throws(
    () => readQuality(data, source.replace("108", "120")),
    /质检报告/,
  );
  const event = { event: "go", grid: "bar" };
  const score = JSON.stringify({
    ...JSON.parse(source),
    performance: { cues: [event] },
  });
  const extra = {
    ...pickup,
    ...event,
    attackFrame: 106666,
    responseFrame: 106680,
  };
  const full = { ...data, cues: [pickup, extra] };
  assert.deepEqual(readQuality(full, score), full);
  assert.throws(() => readQuality(full, source), /质检报告/);
  assert.throws(() => readQuality(data, score), /质检报告/);
  const take = JSON.stringify({
    format: "beaver.take/1",
    revision: "a".repeat(64),
    events: [[1, { trigger: "go" }]],
    frames: 106666,
    rate: 48000,
    source: score,
  });
  const report = {
    revision: "a".repeat(64),
    rate: 48000,
    events: 1,
    bars: 1,
    beats: 4,
    changes: 0,
    replay: { ...pass, loopDelta: null },
    unplayed: ["go"],
    warnings: ["未起音"],
  };
  assert.deepEqual(readTakeQuality(report, take), report);
  const pending = JSON.stringify({
    ...JSON.parse(take),
    events: [[1, { strike: { event: "go", force: 0.6, pan: 0.4 } }]],
  });
  assert.deepEqual(readTakeQuality(report, pending), report);
  assert.throws(
    () => readTakeQuality({ ...report, unplayed: ["other"] }, pending),
    /不符/,
  );
  const rule = {
    signal: "danger",
    state: "tension",
    range: [20, 100],
    cue: "go",
  };
  const boundScore = JSON.stringify({
    ...JSON.parse(source),
    performance: { cues: [event], bindings: [rule] },
  });
  const row = {
    signal: "danger",
    section: null,
    scoreBar: 0,
    state: "tension",
    cue: "go",
    requestFrame: 101866,
    attackFrame: 106666,
    boundaryFrame: 106666,
    intensity: [20, 100],
    deltaPeak: [0.02, 0.07],
  };
  const boundReport = { ...full, bindings: [row] };
  assert.deepEqual(readQuality(boundReport, boundScore), boundReport);
  const mixed = JSON.stringify({
    ...JSON.parse(source),
    performance: {
      mixer: { music: 100, ambience: 50, effects: 80, duck: 50, recover: 300 },
      cues: [event],
      bindings: [{ ...rule, target: "ambience" }],
    },
  });
  const mix = {
    music: 0.12,
    ambience: 0.03,
    effects: 0.06,
    maxDuck: 0.4,
    currentDuck: 0,
  };
  const group = {
    ...full,
    mix,
    bindings: [{ ...row, target: "ambience" }],
    cues: full.cues.map((c) => ({
      ...c,
      effectsRms: 0.011,
      effectsPeak: 0.05,
      effectsResponseFrame: c.attackFrame + 30,
    })),
  };
  assert.deepEqual(readQuality(group, mixed), group);
  assert.throws(() => readQuality(group, boundScore));
  for (const bad of [
    { mix: null },
    { mix: { ...mix, maxDuck: 0.6 } },
    { mix: { ...mix, currentDuck: 0.5 } },
    { bindings: [row] },
    { bindings: [{ ...row, target: "music" }] },
    { cues: full.cues },
    { cues: group.cues.map((c) => ({ ...c, effectsResponseFrame: 100 })) },
  ])
    assert.throws(() => readQuality({ ...group, ...bad }, mixed), /质检报告/);
  const mixedTake = JSON.stringify({ ...JSON.parse(take), source: mixed });
  const recorded = { ...report, mix: { ...mix, maxDuck: 0.5 } };
  assert.deepEqual(readTakeQuality(recorded, mixedTake), recorded);
  assert.throws(() => readTakeQuality(report, mixedTake), /质检报告/);
  for (const invalid of [
    [],
    [{ ...row, signal: "unknown" }],
    [{ ...row, scoreBar: 1 }],
    [{ ...row, attackFrame: 101866 }],
    [{ ...row, intensity: [10, 100] }],
    [{ ...row, deltaPeak: [1, NaN] }],
  ]) {
    assert.throws(
      () => readQuality({ ...full, bindings: invalid }, boundScore),
      /质检报告/,
    );
  }
  const boundTake = JSON.stringify({
    ...JSON.parse(take),
    source: boundScore,
    events: [[1, { binding: { signal: "danger", value: 1 } }]],
  });
  assert.deepEqual(readTakeQuality(report, boundTake), report);
  assert.throws(
    () => readTakeQuality(report, boundTake.replace('"danger"', '"other"')),
    /质检报告/,
  );
  for (const bad of [
    { events: 0 },
    { bars: 2 },
    { beats: 5 },
    { changes: 1 },
    { unplayed: ["missing"] },
    { revision: "b".repeat(64) },
    { replay: pass },
    { replay: { ...report.replay, frames: 106667 } },
  ])
    assert.throws(
      () => readTakeQuality({ ...report, ...bad }, take),
      /质检报告/,
    );
});
