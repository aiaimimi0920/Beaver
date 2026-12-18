import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  Audition,
  stereoBlock,
  type Playing,
  type Render,
  type RenderEvent,
} from "../src/ui/music/audition";
import { cycleDrum, scoreGrid } from "../src/ui/music/score-grid";

const source = readFileSync("resources/music/harbor.bmus", "utf8");

test("editing one drum cell preserves the exact score text and cycles back", () => {
  const grid = scoreGrid(source)!;
  assert.equal(grid.bpm, 108);
  assert.equal(grid.bars.length, 8);
  const original = JSON.parse(source);
  const expected = structuredClone(original);
  expected.bars[1].drums = "k.h.s.h.k.h.s.h.";
  let edited = cycleDrum(source, 1, 15);
  assert.deepEqual(JSON.parse(edited), expected);
  assert.equal([...edited].filter((c, i) => c !== source[i]).length, 1);
  for (let i = 0; i < 3; i++) edited = cycleDrum(edited, 1, 15);
  assert.equal(edited, source);
  for (const bad of [
    "OggS",
    source.slice(0, -3),
    source.replace("beaver.music/1", "other"),
    source.replace("k.h.", "x.h."),
    source.repeat(40),
  ]) {
    assert.equal(scoreGrid(bad), undefined);
    assert.throws(() => cycleDrum(bad, 0, 0), /鼓点位置无效/);
  }
  assert.throws(() => cycleDrum(source, 8, 2));
  assert.throws(() => cycleDrum(source, 0, 16));
});

function host() {
  const voices: { at: number; onended?: () => void }[] = [];
  const clock = {
    currentTime: 0,
    closed: 0,
    resumed: 0,
    async resume() {
      this.resumed++;
    },
    async close() {
      this.closed++;
    },
    createBuffer(channels: number, length: number, rate: number) {
      assert.equal(channels, 2);
      assert.equal(rate, 48000);
      const data = [new Float32Array(length), new Float32Array(length)];
      return {
        duration: length / rate,
        getChannelData: (n: number) => data[n],
      };
    },
    createBufferSource() {
      return {
        at: -1,
        connect() {},
        start(at: number) {
          this.at = at;
          voices.push(this);
        },
      };
    },
  };
  const ctx = clock as unknown as AudioContext;
  const progress: Playing[] = [];
  const errors: unknown[] = [];
  const session = (render: Render, event?: RenderEvent, repeat?: boolean) =>
    new Audition(
      ctx,
      render,
      source,
      "explore",
      ({ bar, mode }) => progress.push({ bar, mode }),
      (error) => errors.push(error),
      event,
      repeat,
    );
  return { clock, ctx, voices, progress, errors, session };
}

test("binary bridge reads only bounded stereo little-endian frames", () => {
  const { ctx } = host();
  const raw = new ArrayBuffer(28800 * 4);
  new Uint8Array(raw).set([0, 128, 255, 127, 255, 255, 0, 64]);
  const block = stereoBlock(ctx, raw, "pickup");
  assert.deepEqual([...block.getChannelData(0).slice(0, 2)], [-1, -1 / 32768]);
  assert.deepEqual(
    [...block.getChannelData(1).slice(0, 2)],
    [32767 / 32768, 0.5],
  );
  assert.equal(block.duration, 0.6);
  for (const bad of [
    null,
    "data:",
    new Uint8Array(raw),
    raw,
    new ArrayBuffer(256001),
    new ArrayBuffer(192001 * 4),
  ])
    assert.throws(() => stereoBlock(ctx, bad, "explore"), /试听数据/);
  assert.throws(
    () => stereoBlock(ctx, new ArrayBuffer(64000 * 4), "pickup"),
    /长度/,
  );
});

function effect(wait: number) {
  const data = new ArrayBuffer(4 + 28800 * 4);
  new DataView(data).setUint32(0, wait, true);
  return data;
}

test("cue solo requests the temporary event at offset zero, never a pickup or a delayed hit", async () => {
  for (const mode of ["ok", "wait", "late", "short"]) {
    const { session, clock, voices, errors } = host();
    const calls: unknown[] = [];
    const player = session(
      async () => assert.fail("pickup rendered"),
      async (...args) => {
        calls.push(args);
        if (mode === "late") player.close();
        return mode === "short"
          ? new ArrayBuffer(4)
          : effect(mode === "wait" ? 1 : 0);
      },
    );
    let done = 0;
    await player.once(
      3,
      { event: "step" },
      async () => "temporary",
      () => done++,
    );
    assert.deepEqual(calls, [["temporary", 3, 0, "step"]]);
    assert.equal(voices.length, mode === "ok" ? 1 : 0);
    voices[0]?.onended?.();
    assert.equal(clock.closed, 1);
    assert.equal(done, mode === "ok" ? 1 : 0);
    assert.equal(errors.length, mode === "short" || mode === "wait" ? 1 : 0);
  }
});

test("solo sends the temporary score to just one pickup block, then releases the context", async () => {
  const { clock, session, voices, errors, progress } = host();
  const calls: unknown[] = [];
  let done = 0;
  const player = session(async (text, bar, part) => {
    calls.push([text, bar, part]);
    return new ArrayBuffer(28800 * 4);
  });
  await player.once(
    7,
    "pickup",
    async (text) => {
      assert.equal(text, source);
      return "temporary";
    },
    () => done++,
  );
  assert.deepEqual(calls, [["temporary", 7, "pickup"]]);
  assert.deepEqual(progress, []);
  assert.equal(voices.length, 1);
  assert.equal(voices[0]?.at, 0);
  assert.equal(player.cursor(), undefined);
  voices[0]!.onended!();
  player.close();
  assert.deepEqual([done, clock.closed, errors.length], [1, 1, 0]);
});

test("one-shot track comparison plays one target bar, without looping or scheduling a pickup", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { clock, session, voices, errors, progress } = host();
  const calls: unknown[] = [];
  const player = session(
    async (text, bar, part) => {
      calls.push([text, bar, part]);
      return new ArrayBuffer(106667 * 4);
    },
    undefined,
    true,
  );
  let done = 0;
  await player.once(
    4,
    "tension",
    async () => "without",
    () => done++,
  );
  await player.pickup();
  t.mock.timers.tick(10000);
  assert.deepEqual(calls, [["without", 4, "tension"]]);
  assert.deepEqual(progress, []);
  assert.equal(voices.length, 1);
  voices[0]!.onended!();
  assert.deepEqual([errors.length, done, clock.closed], [0, 1, 1]);
});

test("late solo edits and frames cannot play after a switch; corrupt blocks fail closed", async () => {
  for (const stage of ["edit", "render", "bad"]) {
    const { clock, session, voices, errors } = host();
    const renders: string[] = [];
    const player = session(async (text) => {
      renders.push(text);
      if (stage === "render") player.close();
      return new ArrayBuffer(stage === "bad" ? 16 : 28800 * 4);
    });
    await player.once(
      0,
      "pickup",
      async () => {
        if (stage === "edit") player.close();
        return "temporary";
      },
      () => assert.fail("unexpected completion"),
    );
    assert.equal(renders.length, stage === "edit" ? 0 : 1);
    assert.equal(voices.length, 0);
    assert.equal(clock.closed, 1);
    assert.equal(errors.length, stage === "bad" ? 1 : 0);
  }
});

test("event schedule uses the audible bar origin, not IPC completion or delayed onended", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { clock, voices, errors, session } = host();
  const calls: unknown[] = [];
  const audition = session(
    async () => new ArrayBuffer(96000 * 4),
    async (_, bar, offset, name) => {
      calls.push([bar, offset, name]);
      clock.currentTime += 0.02;
      return effect(name === "step" ? 0 : 96000 - offset);
    },
  );
  await audition.start();
  clock.currentTime = 0.525;
  await audition.pickup("arrival");
  assert.equal(voices[1]?.at, 2.025);
  clock.currentTime = 1.65;
  t.mock.timers.tick(1650);
  await Promise.resolve();
  clock.currentTime = 2.275;
  await audition.pickup("step");
  assert.deepEqual(calls, [
    [0, 24000, "arrival"],
    [1, 12000, "step"],
  ]);
  assert.equal(voices[3]?.at, clock.currentTime);
  assert.deepEqual(errors, []);
  audition.close();
});

test("bad effect packets, impossible delays and missed deadlines never play off grid", async () => {
  for (const raw of [
    "bad",
    new ArrayBuffer(28800 * 4),
    effect(96001),
    effect(40),
  ]) {
    const { clock, voices, errors, session } = host();
    const audition = session(
      async () => new ArrayBuffer(96000 * 4),
      async () => {
        clock.currentTime += 0.02;
        return raw;
      },
    );
    await audition.start();
    clock.currentTime = 0.25;
    await audition.pickup("combo");
    assert.equal(voices.length, 1);
    assert.match(String(errors[0]), /事件/);
    assert.equal(clock.closed, 1);
  }
});

test("bar scheduling, cue chord and rapid state changes follow the audible clock", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { clock, voices, progress, errors, session } = host();
  const calls: string[] = [];
  const audition = session(async (text, bar, part) => {
    assert.equal(text, source);
    calls.push(bar + ":" + part);
    return new ArrayBuffer((part === "pickup" ? 28800 : 96000) * 4);
  });
  assert.equal(clock.resumed, 0);
  assert.equal(calls.length, 0);
  await audition.start();
  assert.equal(clock.resumed, 1);
  assert.equal(voices[0]?.at, 0.025);
  audition.mode = "tension";
  clock.currentTime = 1.6;
  t.mock.timers.tick(1600);
  await Promise.resolve();
  assert.equal(voices[1]?.at, 2.025);
  audition.mode = "explore";
  await audition.pickup();
  await audition.pickup();
  assert.deepEqual(calls, ["0:explore", "1:tension", "0:pickup"]);
  assert.equal(voices[2]?.at, 0);
  clock.currentTime = 2.04;
  // The host may deliver onended after the next block already started.
  await audition.pickup();
  voices[0]!.onended!();
  assert.equal(calls.at(-1), "1:pickup");
  clock.currentTime = 3.6;
  t.mock.timers.tick(2000);
  await Promise.resolve();
  assert.equal(voices.at(-1)?.at, 4.025);
  clock.currentTime = 4.03;
  voices[1]!.onended!();
  assert.deepEqual(progress, [
    { bar: 0, mode: "explore" },
    { bar: 1, mode: "tension" },
    { bar: 2, mode: "explore" },
  ]);
  audition.close();
  t.mock.timers.tick(10000);
  assert.equal(calls.length, 5);
  assert.deepEqual(errors, []);
  assert.equal(clock.closed, 1);
});

test("comparison can start at the edited bar and uses that chord immediately", async () => {
  const { progress, session, errors } = host();
  const calls: string[] = [];
  const audition = session(async (_, bar, part) => {
    calls.push(bar + ":" + part);
    return new ArrayBuffer((part === "pickup" ? 28800 : 96000) * 4);
  });
  audition.mode = "tension";
  await audition.start(7);
  await audition.pickup();
  audition.close();
  assert.deepEqual(progress, [{ bar: 7, mode: "tension" }]);
  assert.deepEqual(calls, ["7:tension", "7:pickup"]);
  assert.deepEqual(errors, []);
});

test("bar practice synthesizes each pass at the requested index and tracks the scheduled clock", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { clock, session, voices, errors } = host();
  const calls: string[] = [];
  const audition = session(
    async (_, bar, part) => {
      calls.push(bar + ":" + part);
      return new ArrayBuffer((part === "pickup" ? 28800 : 96000) * 4);
    },
    async () => {
      throw new Error(
        "named cue cannot jump into a different chord in this mode",
      );
    },
    true,
  );
  await audition.start(5);
  assert.equal(audition.cursor(), undefined);
  clock.currentTime = 1.025;
  assert.equal(audition.cursor()?.bar, 5);
  assert.ok(Math.abs(audition.cursor()!.fraction - 0.5) < 1e-8);
  audition.mode = "tension";
  clock.currentTime = 1.6;
  t.mock.timers.tick(1600);
  await Promise.resolve();
  clock.currentTime = 2.275;
  assert.equal(audition.cursor()?.fraction, 0.125);
  await audition.pickup("arrival");
  await audition.pickup();
  voices[0]!.onended!();
  assert.deepEqual(calls, ["5:explore", "5:tension", "5:pickup"]);
  assert.deepEqual(errors, []);
  audition.close();
  assert.equal(audition.cursor(), undefined);
  assert.equal(clock.closed, 1);
});

test("slow continuous audition keeps one bar ahead and never overwrites a late transition", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { clock, voices, progress, errors, session } = host();
  const calls: string[] = [];
  const player = session(
    async (_, bar, part) => {
      calls.push(bar + ":" + part);
      clock.currentTime += bar === 2 ? 0.7 : bar === 3 ? 1.47 : 0.1;
      return new ArrayBuffer(96000 * 4);
    },
    async (_, bar, offset) => {
      assert.equal(bar, 3);
      assert.equal(offset, 36000);
      return effect(0);
    },
  );
  await player.start(2);
  player.mode = "tension";
  clock.currentTime = 1.18;
  t.mock.timers.tick(480);
  assert.equal(calls.length, 1);
  clock.currentTime = 1.24;
  t.mock.timers.tick(60);
  await Promise.resolve();
  assert.equal(voices[1]?.at, 2.725);
  player.mode = "explore";
  clock.currentTime = voices[1]!.at + 0.75;
  t.mock.timers.tick(2235);
  await player.pickup("step");
  assert.equal(voices[2]?.at, clock.currentTime);
  assert.equal(calls.length, 2);
  voices[0]!.onended!();
  t.mock.timers.tick(1);
  await Promise.resolve();
  assert.deepEqual(calls, ["2:explore", "3:tension", "4:explore"]);
  assert.equal(voices[3]?.at, 4.725);
  assert.deepEqual(progress.at(-1), { bar: 3, mode: "tension" });
  player.close();
  assert.deepEqual(errors, []);
});

test("a slow practice render gets more lead time but a missed deadline still fails", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { clock, voices, errors, session } = host();
  const costs = [0.65, 0.7, 2.2];
  const audition = session(
    async () => {
      clock.currentTime += costs.shift()!;
      return new ArrayBuffer(96000 * 4);
    },
    undefined,
    true,
  );
  await audition.start(2);
  clock.currentTime = 1.4;
  t.mock.timers.tick(750);
  await Promise.resolve();
  assert.equal(voices.length, 2);
  assert.equal(voices[1]!.at, voices[0]!.at + 2);
  assert.deepEqual(errors, []);
  clock.currentTime = 2.7;
  voices[0]!.onended!();
  clock.currentTime = 3.4;
  t.mock.timers.tick(2000);
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(voices.length, 2);
  assert.match(String(errors[0]), /未赶上/);
  assert.equal(clock.closed, 1);
});

test("closing a draft discards late audio, and errors stop instead of falling back", async () => {
  const { clock, voices, progress, errors, session } = host();
  let resolve!: (raw: ArrayBuffer) => void;
  const late = session(
    () =>
      new Promise<ArrayBuffer>((done) => {
        resolve = done;
      }),
  );
  const starting = late.start();
  await Promise.resolve();
  late.close();
  resolve(new ArrayBuffer(64000 * 4));
  await starting;
  assert.deepEqual(
    [voices.length, progress.length, errors.length, clock.closed],
    [0, 0, 0, 1],
  );
  const rejected = session(async () => {
    throw new Error("第 2 小节：音级无效");
  });
  await rejected.start();
  rejected.close();
  assert.match(String(errors[0]), /第 2 小节/);
  assert.deepEqual(
    [voices.length, progress.length, errors.length, clock.closed],
    [0, 0, 1, 2],
  );
});
