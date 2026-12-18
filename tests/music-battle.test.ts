import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MusicRoom } from "../src/ui/music/MusicRoom";
import {
  BattleSession,
  playback,
  type BattleBridge,
  type BattleStatus,
} from "../src/ui/music/battle";

test("the native room opens silently on the battle, preserving the old rain-only bridge", () => {
  const silent = async () => assert.fail("no autoplay");
  const html = renderToStaticMarkup(
    createElement(MusicRoom, { rain: silent, battle: silent }),
  );
  for (const name of [
    "朔风行",
    "雨停以后",
    "只听配乐",
    "短战",
    "持久战",
    "骤停",
    "自由演奏",
  ])
    assert.ok(html.includes(name));
  assert.match(html, /aria-pressed="true">主题对照<small>35 秒/);
  assert.match(html, /aria-pressed="false">原版/);
  assert.match(html, /aria-pressed="true">合奏版/);
  assert.match(html, /disabled="">同输入重听/);
  assert.doesNotMatch(html, /叠加操作提示音|aria-label="改变战况"/);
  const old = renderToStaticMarkup(createElement(MusicRoom, { rain: silent }));
  assert.match(old, /雨停以后/);
  assert.doesNotMatch(old, /朔风行/);
});

const first: BattleStatus = {
  id: 1,
  orchestration: "ensemble",
  ready: true,
  done: false,
  played: 0,
  total: 48000 * 300,
  section: "call",
  changes: 0,
  canReplay: false,
  error: null,
};
const end: BattleStatus = {
  ...first,
  done: true,
  played: 48000,
  total: 48000,
  section: "end",
  changes: 1,
  canReplay: true,
};
const start = playback("live", "ensemble", false);

test("switching from a battle with cues to either pure music mode silences cues on both versions", () => {
  for (const mode of ["compare", "listen"] as const) {
    assert.deepEqual(playback(mode, "ensemble", true), {
      op: "start",
      mode,
      orchestration: "ensemble",
      cues: false,
    });
    assert.deepEqual(playback(mode, "original", true, 7), {
      op: "replay",
      id: 7,
      orchestration: "original",
      cues: false,
    });
  }
});

test("delayed progress only observes the device; replay changes orchestration and then cues on the same input", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const sent: unknown[] = [];
  const updates: BattleStatus[] = [];
  let id = 1;
  const bridge: BattleBridge = async (req) => {
    sent.push(req);
    if (req.op === "replay") id++;
    const report = req.op === "watch" ? end : first;
    return id === 1
      ? report
      : { ...report, id, orchestration: "original", total: end.total };
  };
  const make = () =>
    new BattleSession(
      bridge,
      (s) => updates.push(s),
      (e) => assert.fail(String(e)),
    );
  const live = make();
  await live.open(start);
  await live.control("resolve");
  t.mock.timers.tick(1000);
  await Promise.resolve();
  await live.control("press");
  for (const cues of [false, true]) {
    const previous = updates.at(-1)!;
    assert.ok(previous.canReplay);
    await make().open(playback("live", "original", cues, previous.id));
    t.mock.timers.tick(150);
    await Promise.resolve();
  }
  t.mock.timers.tick(2000);
  assert.deepEqual(sent, [
    start,
    { op: "control", id: 1, signal: "resolve" },
    { op: "watch", id: 1 },
    { op: "replay", id: 1, orchestration: "original", cues: false },
    { op: "watch", id: 2 },
    { op: "replay", id: 2, orchestration: "original", cues: true },
    { op: "watch", id: 3 },
  ]);
  assert.deepEqual(updates, [
    first,
    end,
    { ...first, id: 2, orchestration: "original", total: end.total },
    { ...end, id: 2, orchestration: "original" },
    { ...first, id: 3, orchestration: "original", total: end.total },
    { ...end, id: 3, orchestration: "original" },
  ]);
});

test("leaving or stopping before the device opens cannot strand a new player", async () => {
  for (const leave of [true, false]) {
    let reply!: (v: unknown) => void;
    const pending = new Promise((resolve) => {
      reply = resolve;
    });
    const seen: unknown[] = [];
    const session = new BattleSession(
      async (req) => {
        seen.push(req);
        return req.op === "start" ? pending : end;
      },
      () => {},
      (e) => assert.fail(String(e)),
    );
    const opening = session.open(start);
    if (leave) session.dispose();
    else await session.stop();
    reply(first);
    await opening;
    session.dispose();
    assert.deepEqual(seen, [
      start,
      ...(leave ? [] : [{ op: "stop", id: 1 }]),
      { op: "forget", id: 1 },
    ]);
  }
});

test("a malformed packet, wrong orchestration, alien ticket or regressing frame releases only this session", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  for (const [opening, watch] of [
    [{ ...first, played: 123 }, end],
    [{ ...first, orchestration: undefined }, end],
    [{ ...first, orchestration: "original" }, end],
    [first, { ...end, orchestration: "original" }],
    [first, { ...end, id: 2 }],
    [{ ...first, played: 2400 }, first],
    [first, { ...end, error: "首次试听失败" }],
  ]) {
    const seen: unknown[] = [];
    const errors: unknown[] = [];
    const session = new BattleSession(
      async (req) => {
        seen.push(req);
        return req.op === "start" ? opening : watch;
      },
      () => {},
      (e) => errors.push(e),
    );
    await session.open(start);
    t.mock.timers.tick(150);
    await Promise.resolve();
    assert.equal(errors.length, 1);
    assert.deepEqual(seen.at(-1), { op: "forget", id: 1 });
  }
});

test("control and stop cannot acknowledge a different orchestration", async () => {
  const session = new BattleSession(
    async (req) =>
      req.op === "start" ? first : { ...first, orchestration: "original" },
    () => {},
    (e) => assert.fail(String(e)),
  );
  await session.open(start);
  await assert.rejects(session.control("ease"), /编制不符/);
  await assert.rejects(session.stop(), /编制不符/);
  session.dispose();
});

test("a failed replay can retry the preserved input without starting a new battle", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const failed = { ...end, id: 2, played: 0, error: "原生队列欠载，已停止" };
  const updates: BattleStatus[] = [];
  const make = (bridge: BattleBridge) =>
    new BattleSession(
      bridge,
      (s) => updates.push(s),
      (e) => assert.fail(String(e)),
    );
  await make(async (req) =>
    req.op === "watch" ? failed : { ...first, id: 2 },
  ).open(playback("live", "ensemble", false, end.id));
  t.mock.timers.tick(150);
  await Promise.resolve();
  const previous = updates.at(-1)!;
  assert.deepEqual(previous, failed);
  await make(async (req) => {
    assert.deepEqual(req, {
      op: "replay",
      id: 2,
      orchestration: "original",
      cues: false,
    });
    return { ...end, id: 3, orchestration: "original" };
  }).open(playback("live", "original", false, previous.id));
  assert.equal(updates.at(-1)!.error, null);
});

test("a device failure is terminal and does not expose a false replay", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const updates: BattleStatus[] = [];
  const failed = { ...first, done: true, error: "原生队列欠载，已停止" };
  let calls = 0;
  const session = new BattleSession(
    async () => (++calls === 1 ? first : failed),
    (s) => updates.push(s),
    (e) => assert.fail(String(e)),
  );
  await session.open(start);
  t.mock.timers.tick(150);
  await Promise.resolve();
  t.mock.timers.tick(500);
  assert.equal(calls, 2);
  assert.deepEqual(updates, [first, failed]);
});
