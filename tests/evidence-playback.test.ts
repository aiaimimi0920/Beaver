import assert from "node:assert/strict";
import test from "node:test";
import { guardEvidencePlayback } from "../src/ui/validation/evidence-playback";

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
