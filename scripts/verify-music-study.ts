// Drive the production UI planners with real Rust reports. Reopen their
// exact control texts and compare regenerated audio metrics, not a UI mock.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { readQuality, readTakeQuality } from "../src/ui/music/quality-report";
import {
  bindingStudies,
  cueStudies,
  studyTake,
  transitionStudy,
  type Study,
} from "../src/ui/music/quality-study";

const exe = path.resolve(
  "target/debug/examples",
  process.platform === "win32" ? "study.exe" : "study",
);
function run(mode: "score" | "transition" | "pair", input: string) {
  return JSON.parse(
    execFileSync(exe, [mode], {
      input,
      encoding: "utf8",
      windowsHide: true,
      timeout: 180000,
    }),
  );
}

function load(file: string) {
  const absolute = path.resolve(file);
  if (process.platform === "win32") assert(/^C:\\/i.test(absolute));
  assert.match(absolute, /\.bmus$/);
  const stat = fs.lstatSync(absolute);
  assert(stat.isFile() && stat.size <= 32768);
  const bytes = fs.readFileSync(absolute);
  assert(bytes.byteLength <= 32768);
  return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(
    bytes,
  );
}

async function check(name: string, source: string) {
  const report = readQuality(run("score", source), source);
  const transition = await studyTake(source, transitionStudy(report));
  const replay = readTakeQuality(run("transition", transition), transition);
  assert.deepEqual(replay.replay, report.live);
  assert.deepEqual(replay.mix, report.mix);
  assert.equal(replay.changes, 2);
  assert.deepEqual(replay.unplayed, []);
  async function compare(choices: Study[], start: number) {
    const [reference, ...rest] = await Promise.all(
      choices.map((s) => studyTake(source, s)),
    );
    return rest.map((variant) => {
      const result = run("pair", JSON.stringify({ reference, variant, start }));
      assert.equal(result.frames, choices[0]!.frames);
      return result;
    });
  }
  const cues = [];
  for (const cue of report.cues) {
    const [actual] = await compare(cueStudies(cue), cue.attackFrame);
    assert.deepEqual(actual.bars[0], [0, 0, "tension"]);
    for (const k of [
      "deltaPeak",
      "deltaRms",
      "backingRms",
      "responseFrame",
    ] as const)
      assert.equal(actual[k], cue[k], name + " " + cue.event + " " + k);
    cues.push({
      event: cue.event,
      attack: cue.attackFrame,
      response: actual.responseFrame,
      deltaRms: actual.deltaRms,
      effectsRms: cue.effectsRms,
      effectsResponse: cue.effectsResponseFrame,
    });
  }
  const bindings = [];
  for (const row of report.bindings) {
    const sides = await compare(bindingStudies(row), row.requestFrame);
    const initial = row.state === "explore" ? "tension" : "explore";
    for (const side of sides)
      assert.deepEqual(side.bars, [
        [0, 0, initial],
        [row.boundaryFrame, row.scoreBar, row.state ?? initial],
      ]);
    const peaks = sides.map((s) => s.deltaPeak);
    assert.deepEqual(peaks, row.deltaPeak);
    bindings.push({ signal: row.signal, peaks });
  }
  console.log(
    JSON.stringify({
      name,
      revision: replay.revision,
      frames: replay.replay.frames,
      controls: 1 + 2 * cues.length + 3 * bindings.length,
      cues,
      bindings,
      warnings: report.warnings,
    }),
  );
}

async function main() {
  const files = process.argv.slice(2);
  if (files.length) {
    for (const file of files) await check(path.basename(file), load(file));
    return;
  }
  await check("harbor", load("resources/music/harbor.bmus"));
  const score = JSON.parse(load("resources/music/rain.bmus"));
  score.performance.bindings = [
    {
      signal: "danger",
      section: "clouds",
      state: "tension",
      cue: "arrival",
      range: [15, 90],
    },
  ];
  score.studio.instruments[1].model = "bowed";
  await check("bowed-jump", JSON.stringify(score));
  score.performance.mixer = {
    music: 100,
    ambience: 90,
    effects: 100,
    duck: 100,
    recover: 200,
  };
  score.performance.bindings.push({
    signal: "quiet",
    state: "explore",
    target: "effects",
    range: [0, 100],
  });
  score.performance.cues[0].level = 2;
  score.studio.instruments[0].attack = 400;
  await check("duck-and-gain", JSON.stringify(score));
}

void main().catch((err: unknown) => {
  console.error(err);
  process.exitCode = 1;
});
