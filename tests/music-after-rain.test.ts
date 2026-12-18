import assert from "node:assert/strict";
import test from "node:test";
import {
  RainSession,
  type Progress,
  type RainBridge,
  type Trace,
} from "../src/ui/music/after-rain";
import { renderToStaticMarkup } from "react-dom/server";
import { createElement } from "react";
import { AfterRain } from "../src/ui/music/AfterRain";

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((ok) => {
    resolve = ok;
  });
  return { promise, resolve };
}

test("no project or score is required, and no variant is revealed or played on entry", () => {
  const html = renderToStaticMarkup(
    createElement(AfterRain, {
      bridge: async () => assert.fail("must not autoplay"),
    }),
  );
  assert.match(html, /雨停以后/);
  assert.match(html, /开始试听/);
  assert.doesNotMatch(html, /能量传递|\.bmus/);
});

const ticket = new Uint32Array([7]).buffer;
const packet = (frame: number) => {
  const bytes = new ArrayBuffer(8 + 2400 * 4);
  new Uint32Array(bytes, 0, 2).set([7, frame]);
  new Int16Array(bytes, 8).set([16384, -8192]);
  return bytes;
};

function setup(send: RainBridge, replay?: Trace, coupled = false) {
  const output: { at: number; onended?: () => void }[] = [];
  const progress: Progress[] = [];
  const ctx = {
    currentTime: 0,
    closed: 0,
    async resume() {},
    async close() {
      this.closed++;
    },
    createBuffer(channels: number, n: number, rate: number) {
      assert.deepEqual([channels, n, rate], [2, 2400, 48000]);
      const data = [new Float32Array(n), new Float32Array(n)];
      return { getChannelData: (i: number) => data[i] };
    },
    createBufferSource() {
      return {
        buffer: null as AudioBuffer | null,
        at: 0,
        connect() {},
        start(t: number) {
          assert.equal(this.buffer!.getChannelData(0)[0], 0.5);
          assert.equal(this.buffer!.getChannelData(1)[0], -0.25);
          this.at = t;
          output.push(this);
        },
      };
    },
  };
  const result = deferred<{ trace?: Trace; error?: unknown }>();
  const session = new RainSession(
    ctx as unknown as AudioContext,
    send,
    coupled,
    replay,
    (event) => progress.push(event),
    (trace, error) => result.resolve({ trace, error }),
  );
  return { ctx, output, progress, session, result: result.promise };
}

test("monitor switching never enters the gesture log; both replays send identical input frames", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const sent: unknown[] = [];
  const bridge: RainBridge = async (req) => {
    if (req.op === "open") return ticket;
    if (req.op === "pump") {
      sent.push([req.frame, req.coupled, req.touches]);
      return packet(req.frame);
    }
  };
  const live = setup(bridge);
  await live.session.start();
  assert.ok(live.session.touch("light"));
  assert.ok(live.session.touch("firm"));
  live.session.coupled = true;
  live.ctx.currentTime = 0.024;
  t.mock.timers.tick(24);
  await Promise.resolve();
  await live.session.stop();
  const { trace } = await live.result;
  assert.equal(trace?.count, 2);
  assert.equal(trace.frames, 4800);
  assert.equal(live.ctx.closed, 1);
  assert.deepEqual(sent, [
    [0, false, []],
    [2400, true, ["light", "firm"]],
  ]);
  for (const coupled of [true, false]) {
    sent.length = 0;
    const replay = setup(bridge, trace, coupled);
    await replay.session.start();
    assert.equal(replay.session.touch("firm"), false);
    replay.ctx.currentTime = 0.024;
    t.mock.timers.tick(24);
    await Promise.resolve();
    assert.deepEqual(sent, [
      [0, coupled, []],
      [2400, coupled, ["light", "firm"]],
    ]);
    assert.deepEqual(
      replay.output.map((v) => v.at),
      live.output.map((v) => v.at),
    );
    assert.equal(replay.progress.length, 0);
    replay.output[0]!.onended!();
    assert.equal(replay.progress[0]!.count, 0);
    replay.output.at(-1)!.onended!();
    assert.equal(replay.progress[1]!.count, 2);
    assert.deepEqual(await replay.result, {
      trace: undefined,
      error: undefined,
    });
    assert.equal(replay.ctx.closed, 1);
  }
});

test("a delayed WebView turn still schedules consecutive audio without a gap or early gesture display", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const live = setup(async (req) =>
    req.op === "pump" ? packet(req.frame) : ticket,
  );
  await live.session.start();
  assert.ok(live.session.touch("light"));
  live.ctx.currentTime = 0.13;
  t.mock.timers.tick(130);
  await Promise.resolve();
  assert.equal(live.output.length, 2);
  assert.ok(live.output[1]!.at >= live.ctx.currentTime);
  assert.equal(live.output[1]!.at, live.output[0]!.at + 2400 / 48000);
  assert.equal(live.progress.length, 0);
  live.output[0]!.onended!();
  assert.equal(live.progress[0]!.count, 0);
  await live.session.stop();
  live.output[1]!.onended!();
  assert.equal(live.progress.length, 1);
});

test("stopping during open or pump reclaims the native handle exactly once", async () => {
  for (const wait of ["open", "pump"]) {
    const pending = deferred<ArrayBuffer>();
    const started = deferred<void>();
    const closed: number[] = [];
    const { session, output, ctx } = setup(async (req) => {
      if (req.op === wait) {
        started.resolve();
        return pending.promise;
      }
      if (req.op === "close") closed.push(req.id);
      return ticket;
    });
    void session.start();
    await started.promise;
    const closing = session.stop();
    pending.resolve(wait === "open" ? ticket : packet(0));
    await closing;
    await session.stop();
    assert.equal(ctx.closed, 1);
    assert.deepEqual(closed, [7]);
    assert.equal(output.length, 0);
  }
});

test("reject stale frames and stop on scheduling underflow instead of silently skipping", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const bad = setup(async (req) => (req.op === "open" ? ticket : packet(2400)));
  await assert.rejects(bad.session.start(), /帧号/);
  assert.ok((await bad.result).error);
  assert.equal(bad.output.length, 0);
  const late = setup(async (req) =>
    req.op === "pump" ? packet(req.frame) : ticket,
  );
  await late.session.start();
  late.ctx.currentTime = 0.4;
  t.mock.timers.tick(400);
  const { error, trace } = await late.result;
  assert.match(String(error), /缓冲不足/);
  assert.equal(trace, undefined);
  assert.equal(late.output.length, 1);
  assert.equal(late.ctx.closed, 1);
});
