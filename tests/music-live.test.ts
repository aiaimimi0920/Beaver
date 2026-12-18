import assert from "node:assert/strict";
import test from "node:test";
import { LiveSession, type StreamBridge } from "../src/ui/music/live-session";

const ticket = new Uint32Array([12]).buffer;
function packet(frame: number, end = 28800000) {
  const raw = new ArrayBuffer(24 + 4 * Math.min(4800, end - frame));
  new Uint32Array(raw, 0, 6).set([
    frame,
    end,
    0,
    ...(frame === 0 ? [1, 5, 1] : [0, 0, 0]),
  ]);
  return raw;
}

function rehearsal(send: StreamBridge, replay = false, expected?: number) {
  const voices: { at: number; onended?: () => void }[] = [];
  const ctx = {
    currentTime: 0,
    closed: 0,
    async resume() {},
    async close() {
      this.closed++;
    },
    createBuffer(_: number, n: number) {
      return { getChannelData: () => new Float32Array(n) };
    },
    createBufferSource() {
      return {
        at: 0,
        connect() {},
        start(t: number) {
          this.at = t;
          voices.push(this);
        },
      };
    },
  };
  const progress: number[] = [];
  const positions: unknown[] = [];
  const levels: unknown[] = [];
  const finished: unknown[] = [];
  const live = new LiveSession(
    ctx as unknown as AudioContext,
    send,
    replay,
    (frame, _, position, mix) => {
      progress.push(frame);
      if (mix) levels.push(mix);
      if (position) positions.push(position);
    },
    (record, error) => finished.push({ record, error }),
    expected,
  );
  return { live, ctx, voices, progress, positions, levels, finished };
}

test("faders coalesce by group, respect bindings, and display measured positions", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const calls: unknown[] = [];
  const extended = (frame: number) => {
    const raw = new ArrayBuffer(40 + 4800 * 4);
    new Uint8Array(raw).set(new Uint8Array(packet(frame)));
    new Uint32Array(raw)[5] = frame === 0 ? 3 : 2;
    new Float32Array(raw, 24, 4).set([0.75, 0.5, 1, 0.25]);
    return raw;
  };
  const { live, levels, ctx } = rehearsal(async (req) => {
    if (req.op === "open") return ticket;
    if (req.op === "pump") {
      calls.push(req.actions);
      return extended(req.frame);
    }
  });
  await live.start("score");
  live.input({ mix: { bus: "music", value: 0.25 } });
  live.input({ mix: { bus: "effects", value: 1 } });
  live.input({ mix: { bus: "music", value: 0.5 } });
  live.input({ binding: { signal: "inside", value: 1 } });
  live.input({ mix: { bus: "music", value: 0.75 } });
  ctx.currentTime = 0.075;
  t.mock.timers.tick(75);
  await Promise.resolve();
  assert.deepEqual(calls[1], [
    { mix: { bus: "effects", value: 1 } },
    { mix: { bus: "music", value: 0.5 } },
    { binding: { signal: "inside", value: 1 } },
    { mix: { bus: "music", value: 0.75 } },
  ]);
  assert.deepEqual(levels[1], {
    music: 0.75,
    ambience: 0.5,
    effects: 1,
    duck: 0.25,
  });
  await live.close();
  const bad = extended(0);
  new Float32Array(bad)[7] = NaN;
  const broken = rehearsal(async (req) => (req.op === "open" ? ticket : bad));
  await assert.rejects(broken.live.start("score"), /实演混音/);
  assert.deepEqual(broken.voices, []);
});

test("rehearsal batches controls on the next block and saves only the textual receipt", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const calls: unknown[] = [];
  const record = JSON.stringify({ format: "beaver.take/1", events: [] });
  const { live, ctx, voices, progress, positions, finished } = rehearsal(
    async (req) => {
      calls.push(req);
      if (req.op === "open") return ticket;
      if (req.op === "close") return new TextEncoder().encode(record).buffer;
      return packet(req.frame);
    },
  );
  await live.start("score");
  live.input({ intensity: 0.1 });
  live.input({ trigger: "combo" });
  live.input({ strike: { event: "step", force: 0.25, pan: -1 } });
  live.input({ strike: { event: "step", force: 1, pan: 0.8 } });
  live.input({ intensity: 0.3 });
  live.input({ binding: { signal: "danger", value: 0.75 } });
  live.input({ intensity: 0.4 });
  live.input({ intensity: 0.5 });
  live.input({ state: "tension" });
  ctx.currentTime = 0.075;
  t.mock.timers.tick(75);
  await Promise.resolve();
  assert.deepEqual(progress, [4800, 9600]);
  assert.deepEqual(positions, [{ bar: 1, scoreBar: 5, mode: "tension" }]);
  assert.equal(voices[1]?.at, 0.055 + 0.1);
  assert.deepEqual(calls[2], {
    op: "pump",
    id: 12,
    frame: 4800,
    actions: [
      { trigger: "combo" },
      { strike: { event: "step", force: 0.25, pan: -1 } },
      { strike: { event: "step", force: 1, pan: 0.8 } },
      { intensity: 0.3 },
      { binding: { signal: "danger", value: 0.75 } },
      { intensity: 0.5 },
      { state: "tension" },
    ],
  });
  await live.close(true);
  await live.close(true);
  assert.deepEqual(calls[3], { op: "close", id: 12, save: true });
  assert.deepEqual(finished, [{ record, error: undefined }]);
  assert.equal(ctx.closed, 1);
});

test("saving during a pump records the final click once at the next frame without extra playback", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const calls: unknown[] = [];
  let release!: (raw: ArrayBuffer) => void;
  const { live, ctx, voices, finished } = rehearsal(async (req) => {
    calls.push(req);
    if (req.op === "open") return ticket;
    if (req.op === "close")
      return new TextEncoder().encode('{"format":"beaver.take/1"}').buffer;
    if (req.frame === 4800)
      return new Promise<ArrayBuffer>((r) => {
        release = r;
      });
    return packet(req.frame);
  });
  await live.start("score");
  ctx.currentTime = 0.075;
  t.mock.timers.tick(75);
  const last = { strike: { event: "step", force: 0.75, pan: -1 } };
  live.input(last);
  const saved = live.close(true);
  live.input(last);
  release(packet(4800));
  await saved;
  assert.deepEqual(calls.slice(3), [
    { op: "pump", id: 12, frame: 9600, actions: [last] },
    { op: "close", id: 12, save: true },
  ]);
  assert.equal(voices.length, 1);
  assert.equal(ctx.closed, 1);
  assert.deepEqual(finished, [
    { record: '{"format":"beaver.take/1"}', error: undefined },
  ]);
});

test("cancel while opening closes the late token without rendering or writing", async () => {
  let release!: (arg: unknown) => void;
  const calls: unknown[] = [];
  const { live, voices } = rehearsal(async (req) => {
    calls.push(req);
    if (req.op === "open")
      return new Promise((done) => {
        release = done;
      });
  });
  const started = live.start("draft");
  await Promise.resolve();
  const closed = live.close();
  release(ticket);
  await Promise.all([started, closed]);
  assert.deepEqual(calls, [
    { op: "open", source: "draft", replay: false },
    { op: "close", id: 12, save: false },
  ]);
  assert.equal(voices.length, 0);
});

test("a study rejects a valid stream with a different end before playing any audio", async () => {
  const { live, voices, ctx } = rehearsal(
    async (req) => (req.op === "open" ? ticket : packet(0, 114512)),
    true,
    114513,
  );
  await assert.rejects(live.start("study"), /实演帧数/);
  assert.equal(voices.length, 0);
  assert.equal(ctx.closed, 1);
});

test("replay finishes on the exact short block and rejects corrupt streams", async () => {
  const calls: unknown[] = [];
  const { live, voices, progress } = rehearsal(async (req) => {
    calls.push(req);
    if (req.op === "open") return ticket;
    if (req.op === "pump") return packet(0, 51);
  }, true);
  await live.start("take");
  assert.deepEqual(progress, [51]);
  voices[0]!.onended!();
  await Promise.resolve();
  await Promise.resolve();
  assert.deepEqual(calls.at(-1), { op: "close", id: 12, save: false });
  const invalid = packet(0);
  new DataView(invalid).setUint32(16, 33, true);
  for (const bad of [
    invalid,
    packet(1),
    packet(0, 28800001),
    new ArrayBuffer(25),
    "text",
  ]) {
    const broken = rehearsal(
      async (req) => (req.op === "open" ? ticket : bad),
      true,
    );
    await assert.rejects(broken.live.start("take"), /实演/);
    assert.equal(broken.voices.length, 0);
    assert.equal(broken.ctx.closed, 1);
  }
});
