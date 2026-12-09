import assert from "node:assert/strict";
import test from "node:test";
import {
  guardEvidencePlayback,
  pairedBaselineKeyframeTime,
} from "../src/ui/validation/evidence-playback";

class Playback extends EventTarget {
  paused = true;
  currentTime = 0;
  playCount = 0;
  pauseCount = 0;

  play() {
    this.playCount++;
    this.paused = false;
    this.dispatchEvent(new Event("play"));
  }

  pause() {
    this.pauseCount++;
    this.paused = true;
  }
}

class Owner extends EventTarget {
  hidden = false;

  changeVisibility(hidden: boolean) {
    this.hidden = hidden;
    this.dispatchEvent(new Event("visibilitychange"));
  }
}

test("hiding a review stops both videos, retains exact time and does not resume either", () => {
  const owner = new Owner();
  const current = new Playback();
  const baseline = new Playback();
  const positions: number[] = [];
  const record = (value: number) => positions.push(value);
  const oldCurrent = guardEvidencePlayback(current, owner, true, record);
  const oldBaseline = guardEvidencePlayback(baseline, owner, true);
  current.play();
  baseline.play();
  assert.equal(current.paused, false);
  assert.equal(baseline.paused, false);
  current.currentTime = 2.43;
  baseline.currentTime = 1.32;

  oldCurrent();
  oldBaseline();
  const hiddenCurrent = guardEvidencePlayback(current, owner, false, record);
  const hiddenBaseline = guardEvidencePlayback(baseline, owner, false);
  assert.equal(current.paused, true);
  assert.equal(baseline.paused, true);
  assert.deepEqual(positions, [2.43]);
  hiddenCurrent();
  hiddenBaseline();
  const reopenedCurrent = guardEvidencePlayback(current, owner, true, record);
  const reopenedBaseline = guardEvidencePlayback(baseline, owner, true);
  assert.equal(current.currentTime, 2.43);
  assert.equal(baseline.currentTime, 1.32);
  assert.equal(current.playCount, 1);
  assert.equal(baseline.playCount, 1);
  assert.equal(current.paused, true);
  assert.equal(baseline.paused, true);
  current.play();
  assert.equal(current.paused, false);
  reopenedCurrent();
  reopenedBaseline();
});

test("a late play in a hidden pane is stopped and cannot advance a remembered position", () => {
  const owner = new Owner();
  const media = new Playback();
  media.currentTime = 1.25;
  const positions: number[] = [];
  const dispose = guardEvidencePlayback(media, owner, false, (time) =>
    positions.push(time),
  );
  media.play();
  assert.equal(media.paused, true);
  assert.equal(media.pauseCount, 1);
  assert.deepEqual(positions, [1.25, 1.25]);
  dispose();
});

test("document visibility pauses until deliberate play and detached media sends no cursor updates", () => {
  const owner = new Owner();
  const media = new Playback();
  const positions: number[] = [];
  const dispose = guardEvidencePlayback(media, owner, true, (time) =>
    positions.push(time),
  );
  media.play();
  media.currentTime = 4.18;
  owner.changeVisibility(true);
  owner.changeVisibility(false);
  assert.deepEqual(positions, [4.18]);
  assert.equal(media.paused, true);
  media.play();
  assert.equal(media.paused, false);
  dispose();
  assert.equal(media.paused, true);
  owner.changeVisibility(true);
  assert.deepEqual(positions, [4.18]);
});

function range(values: [number, number][]): TimeRanges {
  return {
    length: values.length,
    start: (index) => values[index]![0],
    end: (index) => values[index]![1],
  };
}

function timelinePair() {
  const current = {
    id: "now-video",
    kind: "video",
    point: "recording",
    start: 0,
    end: 7,
  };
  const keyframe = {
    id: "now-shot",
    kind: "image",
    point: "open-inventory:keyframe",
    start: 2.25,
    end: 2.25,
  };
  const displayedBaseline = { ...current, id: "baseline-video" };
  const baselineKeyframe = {
    ...keyframe,
    id: "baseline-shot",
    start: 3.85,
    end: 3.85,
  };
  const baseline = {
    integrityError: null as string | null,
    record: { snapshotId: "historical", source: "user" },
    run: {
      projectId: "project",
      snapshotId: "historical",
      evidence: [displayedBaseline, baselineKeyframe],
    },
  };
  const run = {
    projectId: "project",
    snapshotId: "candidate",
    evidence: [current, keyframe],
    baseline,
  };
  function media() {
    return {
      readyState: 4,
      duration: 7,
      seekable: range([[0, 7]]),
      error: null,
    };
  }
  return {
    run,
    current,
    keyframe,
    displayedBaseline,
    currentMedia: media(),
    baselineMedia: media(),
  };
}

test("an explicit video keyframe uses the baseline's own corresponding time, not the candidate time", () => {
  const pair = timelinePair();
  assert.equal(pairedBaselineKeyframeTime(pair), 3.85);
  assert.notEqual(pairedBaselineKeyframeTime(pair), pair.keyframe.start);
  assert.equal(
    pairedBaselineKeyframeTime({
      ...pair,
      baselineMedia: {
        ...pair.baselineMedia,
        seekable: range([
          [0, 3],
          [3.5, 5],
        ]),
      },
    }),
    3.85,
  );
});

test("ambiguous, missing, or incorrectly scoped baseline evidence never participates in a paired seek", () => {
  type Pair = ReturnType<typeof timelinePair>;
  const changes: ((pair: Pair) => void)[] = [
    (p) => {
      p.run.baseline.run.evidence.pop();
    },
    (p) => {
      const old = p.run.baseline.run.evidence[1]!;
      p.run.baseline.run.evidence.push({ ...old, id: "duplicate" });
    },
    (p) => {
      const old = p.run.baseline.run.evidence[0]!;
      p.run.baseline.run.evidence.push({ ...old, id: "duplicate-video" });
    },
    (p) => {
      p.run.evidence.push({ ...p.keyframe, id: "ambiguous-current-shot" });
    },
    (p) => {
      p.run.baseline.run.projectId = "other-project";
    },
    (p) => {
      p.run.baseline.record.snapshotId = "other-snapshot";
    },
    (p) => {
      p.run.baseline.integrityError = "evidence changed";
    },
    (p) => {
      p.run.baseline.record.source = "ai";
    },
    (p) => {
      p.displayedBaseline = { ...p.displayedBaseline, id: "stale-video" };
    },
    (p) => {
      p.run.baseline.run.evidence[1]!.point = "different-needle";
    },
  ];
  for (const change of changes) {
    const pair = timelinePair();
    change(pair);
    assert.equal(pairedBaselineKeyframeTime(pair), undefined);
  }
});

test("unknown, not yet loaded, or unseekable media cannot make a pair", () => {
  const pair = timelinePair();
  for (const medium of [
    { ...pair.baselineMedia, readyState: 0 },
    { ...pair.baselineMedia, duration: NaN },
    { ...pair.baselineMedia, duration: 2 },
    { ...pair.baselineMedia, seekable: range([]) },
    {
      ...pair.baselineMedia,
      seekable: range([
        [0, 3],
        [4, 7],
      ]),
    },
  ])
    assert.equal(
      pairedBaselineKeyframeTime({ ...pair, baselineMedia: medium }),
      undefined,
    );
  assert.equal(
    pairedBaselineKeyframeTime({
      ...pair,
      currentMedia: { ...pair.currentMedia, seekable: range([]) },
    }),
    undefined,
  );
  pair.run.baseline.run.evidence[0]!.end = 3;
  assert.equal(pairedBaselineKeyframeTime(pair), undefined);
});
