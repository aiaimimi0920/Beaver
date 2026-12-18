import assert from "node:assert/strict";
import test from "node:test";
import { verifyTrace, verifyTakeTrace } from "../scripts/lib/music-trace";

function cycle(score: string, live: string) {
  return {
    score,
    live,
    replay: live,
    frames: 1761280,
    beats: 67,
    events: 61,
    take: "5".repeat(64),
    timeline: "6".repeat(64),
  };
}
const first = cycle("c".repeat(64), "7".repeat(64));
const second = cycle("d".repeat(64), "8".repeat(64));
const release = {
  editor: false,
  score: "res://music/rain.bmus",
  sha256: "c".repeat(64),
  secondSha256: "d".repeat(64),
  cycles: {
    "res://music/rain.bmus": first,
    "res://music/second.bmus": second,
  },
  renderHash: "e".repeat(64),
  precisionHashes: {
    15: "1".repeat(64),
    19: "2".repeat(64),
    23: "3".repeat(64),
  },
  version: "4.5.1",
  beats: Array.from({ length: 9 }, (_, i) => i),
  bars: [0, 1, 2],
  states: ["explore", "tension", "explore"],
  sections: ["first", "second"],
  quantized: [53333, 106666],
  recordedEvents: 8,
  replayedBeats: 9,
};
const reference = {
  release,
  hashes: {
    "Game.exe": "a".repeat(64),
    "beaver_music_godot.dll": "b".repeat(64),
  },
  ranges: [
    {
      path: "music/rain.bmus",
      sha256: release.sha256,
      offset: 320,
      bytes: 120,
    },
    {
      path: "music/second.bmus",
      sha256: release.secondSha256,
      offset: 700,
      bytes: 400,
    },
  ],
};
const pass = { driver: "Dummy", skips: 0, peak: 0.25, mix: {} };
const receipt = {
  ...release,
  output: {
    ...pass,
    frames: 212345,
    loadedPath: release.score,
    loadedSha256: release.sha256,
  },
  replayOutput: { ...pass, takeFrames: 212345 },
};
const direct = 'pread64(7</game/Game.exe>, ""..., 512, 700) = 400';
const seek = "lseek(14</game/Game.exe>, 320, SEEK_SET) = 320";
const read = 'read(14</game/Game.exe>, ""..., 4096)   = 120';
const trace = [
  "ISOLATED Linux wine-10.0 strace 6.13",
  "    lo: 0 0 0 0",
  ...Object.entries(reference.hashes).map(
    ([name, hash]) => hash + "  /game/" + name,
  ),
  "BEAVER_MUSIC_OK " + JSON.stringify(receipt),
  "THREAD 2",
  "mmap(NULL, 64, PROT_READ, MAP_PRIVATE, 3</game/beaver_music_godot.dll>, 0) = 0xff00",
  seek,
  read,
  "THREAD 15",
  direct,
  "END_TRACE",
  "",
].join("\n");

test("离线检查按实际返回长度覆盖两首乐谱，允许分段与乱序的定位读取", () => {
  const split = trace.replace(
    direct,
    [
      'pread64(7</game/Game.exe>, ""..., 300, 801) = 299',
      'pread64(7</game/Game.exe>, ""..., 300, 700) = 101',
    ].join("\n"),
  );
  const report = verifyTrace(split, reference);
  assert.deepEqual(
    report.scores.map((s) => s.count),
    [1, 2],
  );
  assert.equal(report.files["/game/Game.exe"]?.reads, 3);
  assert.equal(report.comparison.floatBitExact, true);
  assert.equal(report.floatBitExact, true);
  assert.equal(report.cycleComparisons.length, 2);
});

test("首块匹配不能掩盖第二首跨循环的差异，重放及时间线必须完整", () => {
  const drift = trace.replaceAll(second.live, "9".repeat(64));
  const report = verifyTrace(drift, reference);
  assert(report.comparison.floatBitExact);
  assert.deepEqual(
    report.cycleComparisons.map((r) => r.floatBitExact),
    [true, false],
  );
  assert(!report.floatBitExact);
  for (const bad of [
    undefined,
    { ...second, replay: first.live },
    { ...second, score: first.score },
    { ...second, timeline: "9".repeat(64) },
    { ...second, take: "9".repeat(64) },
    { ...second, frames: 1761279 },
    { ...second, beats: 66 },
    { ...second, events: 60 },
  ]) {
    const altered = { ...release.cycles, "res://music/second.bmus": bad };
    const invalid = trace.replace(
      JSON.stringify(release.cycles),
      JSON.stringify(altered),
    );
    assert.throws(() => verifyTrace(invalid, reference));
  }
});

test("改鼓双谱必须实演两版、重放同一时间线且长程声音有差异", () => {
  const score = "res://music/passage.bmus";
  const other = "res://music/second.bmus";
  const make = (path: string, sha256: string) => {
    const live = {
      ...pass,
      rejected: 0,
      mix: { music: 0.305, effects: 0.025, ambience: 0.003 },
    };
    return {
      ...receipt,
      score: path,
      sha256,
      recordedEvents: 3,
      states: [
        ["explore", 0],
        ["tension", 548571],
        ["explore", 685714],
      ],
      sections: [
        ["Harbor", 0],
        ["OpenSea", 548571],
      ],
      beats: Array.from({ length: 21 }, (_, i) => i),
      replayedBeats: 21,
      output: {
        ...live,
        frames: 690000,
        loadedPath: path,
        loadedSha256: sha256,
      },
      replayOutput: { ...live, takeFrames: 690000 },
    };
  };
  const profile = { frames: 2293760, events: 37 };
  const pair = {
    ...make(score, first.score),
    second: make(other, second.score),
    cycles: {
      [score]: { ...first, ...profile },
      [other]: { ...second, ...profile },
    },
  };
  const oracle = {
    ...reference,
    release: pair,
    ranges: [
      { ...reference.ranges[0]!, path: "music/passage.bmus" },
      reference.ranges[1]!,
    ],
  };
  const check = (input: unknown) =>
    verifyTrace(
      trace.replace(JSON.stringify(receipt), JSON.stringify(input)),
      oracle,
    );
  assert(check(pair).floatBitExact);
  const silent = { ...pair.output.mix, effects: 0 };
  for (const bad of [
    {
      output: { ...pair.output, mix: silent },
      replayOutput: { ...pair.replayOutput, mix: silent },
    },
    { second: undefined },
    { second: { ...pair.second, output: pair.output } },
    { second: { ...pair.second, replayedBeats: 9 } },
    {
      second: {
        ...pair.second,
        replayOutput: { ...pair.second.replayOutput, skips: 1 },
      },
    },
    {
      cycles: {
        ...pair.cycles,
        [other]: {
          ...second,
          ...profile,
          live: first.live,
          replay: first.live,
        },
      },
    },
    { cycles: { ...pair.cycles, [other]: second } },
  ])
    assert.throws(() => check({ ...pair, ...bad }));
});

test("长帧实演与重放分别核对本机补帧量、消费、预填和欠载", () => {
  const gap = {
    elapsedUs: 1250000,
    lead: 6144,
    advanced: 60000,
    reserve: 60000,
    consumed: 58000,
    skipsBefore: 0,
    skipsAfter: 0,
    maxPendingBeats: 2,
  };
  const live = { ...gap, stage: "live" };
  const replay = { ...gap, stage: "replay" };
  const timing = { lead: 6144, reserveFrames: 90000 };
  const windows = {
    ...receipt,
    sceneStalls: [live, replay],
    afterCaptureFrames: 220000,
    output: { ...receipt.output, ...timing },
    replayOutput: { ...receipt.replayOutput, ...timing },
  };
  const check = (sceneStalls: unknown) =>
    verifyTrace(
      trace.replace(
        JSON.stringify(receipt),
        JSON.stringify({ ...windows, sceneStalls }),
      ),
      { ...reference, release: windows },
    );
  assert(
    check([{ ...live, advanced: 61000, reserve: 61000 }, replay]).floatBitExact,
  );
  for (const bad of [
    undefined,
    [live],
    [live, live],
    [replay, live],
    [live, { ...replay, skipsAfter: 1 }],
    [{ ...live, lead: 65536 }, replay],
    [{ ...live, consumed: 0 }, replay],
    [live, { ...replay, reserve: 50000 }],
    [live, { ...replay, reserve: 91000, advanced: 91000 }],
  ])
    assert.throws(() => check(bad));
});

test("分档误差证据不能掩盖原始浮点差异", () => {
  const different = trace
    .replace(release.renderHash, "f".repeat(64))
    .replace(release.precisionHashes[23], "4".repeat(64));
  const { comparison } = verifyTrace(different, reference);
  assert.equal(comparison.floatBitExact, false);
  assert(!verifyTrace(different, reference).floatBitExact);
  assert.equal(comparison.maxAbsoluteErrorBound, 2 ** -19);
  assert.throws(() =>
    verifyTrace(
      trace.replace(release.precisionHashes[15], "invalid"),
      reference,
    ),
  );
});

test("打开或映射不算读取，不能跨线程、文件描述符或用相邻资源的预读充数", () => {
  for (const bad of [
    trace.replace(
      read,
      'openat(AT_FDCWD, "Game.exe", O_RDONLY) = 14</game/Game.exe>',
    ),
    trace.replace(
      read,
      "mmap(NULL, 120, PROT_READ, MAP_PRIVATE, 14</game/Game.exe>, 320) = 0xff00",
    ),
    trace.replace(read, "THREAD 6\n" + read),
    trace.replace(read, read.replace("14<", "7<")),
    trace
      .replace(seek, seek.replaceAll("320", "319"))
      .replace("= 120", "= 125"),
    trace.replace(seek, seek.replaceAll("320", "200") + "\n" + read),
    trace.replace(direct, direct.replace("= 400", "= 399")),
    trace.replace("END_TRACE", ""),
  ])
    assert.throws(() => verifyTrace(bad, reference));
});

test("超过 4 KiB 的乐谱须在同一线程、同一描述符上连续读够实际字节", () => {
  const big = {
    ...reference,
    ranges: [{ ...reference.ranges[0]!, bytes: 6514 }, reference.ranges[1]!],
  };
  const first = read.replace("= 120", "= 4096");
  const last = read.replace("= 120", "= 2418");
  const sequence = (tail: string) => trace.replace(read, first + "\n" + tail);
  const result = verifyTrace(sequence(last), big);
  assert.equal(result.scores[0]?.count, 2);
  for (const tail of [
    last.replace("= 2418", "= 2417"),
    last.replace("14<", "15<"),
    "THREAD 7\n" + last,
    "close(14</game/Game.exe>) = 0\n" + last,
    seek + "\n" + last,
    first.replace("= 4096", "= 0") + "\n" + last,
  ])
    assert.throws(
      () => verifyTrace(sequence(tail), big),
      /缺少完整的实际读取证据/,
    );
});

test("拒绝额外网络接口、IP 通信、挂载不符和意外媒体读取", () => {
  for (const bad of [
    trace.replace("lo:", "eth0: 0\nlo:"),
    trace.replace(
      direct,
      direct + "\nconnect(7, {sa_family=AF_INET6}, 28) = 0",
    ),
    trace.replace(reference.hashes["Game.exe"], "0".repeat(64)),
    trace.replace(read, 'read(2</tmp/Hidden.FLAC>, ""..., 4) = 4\n' + read),
  ])
    assert.throws(() => verifyTrace(bad, reference));
});

test("不接受编辑器回执、错误节目、节拍改变、欠载或重放不完整", () => {
  for (const change of [
    { editor: true },
    { score: "res://music/wrong.bmus" },
    { beats: [3] },
    { output: { ...receipt.output, skips: 1 } },
    { replayOutput: { ...receipt.replayOutput, takeFrames: 212344 } },
  ]) {
    const bad = trace.replace(
      JSON.stringify(receipt),
      JSON.stringify({ ...receipt, ...change }),
    );
    assert.throws(() => verifyTrace(bad, reference));
  }
});

test("开场记录必须在旧游戏之外单次完成，核对实际加载版本、时间线、音效与读取", () => {
  const path = "music/opening.btake";
  const score = "res://" + path;
  const output = {
    ...pass,
    loadedPath: score,
    loadedSha256: release.sha256,
    rejected: 4,
    frames: 53000,
    takeFrames: 48000,
    mix: {
      music: 0.31,
      effects: 0.22,
      ambience: 0.02,
      maxDuck: 0.35,
      currentDuck: 0,
    },
  };
  const proof = {
    editor: false,
    version: "4.5.1",
    completions: 1,
    score,
    sha256: release.sha256,
    beats: [
      [0, 0, 0, "explore"],
      [26666, 0, 1, "explore"],
    ],
    bars: [[0, 0, 0, "intro"]],
    leftDb: -20,
    rightDb: -22,
    output,
  };
  const expected = {
    ...reference,
    release: proof,
    ranges: [{ ...reference.ranges[0]!, path }],
  };
  const simulate = (change: object) =>
    trace.replace(
      JSON.stringify(receipt),
      JSON.stringify({ ...proof, ...change }),
    );
  assert.equal(verifyTakeTrace(simulate({}), expected).scores[0]?.count, 1);
  const tail = {
    from: 8192,
    to: 66560,
    elapsedUs: 1250000,
    advanced: 58368,
    reserve: 58368,
  };
  const end = {
    generatorReleased: true,
    tailStall: tail,
    output: { ...output, frames: 70000 },
  };
  const current = { ...expected, release: { ...proof, ...end } };
  verifyTakeTrace(simulate(end), current);
  for (const bad of [
    { generatorReleased: false },
    { tailStall: undefined },
    { tailStall: { ...tail, to: 47000 } },
    { tailStall: { ...tail, from: 48001 } },
    { tailStall: { ...tail, to: 71000 } },
  ])
    assert.throws(() => verifyTakeTrace(simulate({ ...end, ...bad }), current));
  for (const change of [
    { completions: 2 },
    { beats: proof.beats.slice(1) },
    { rightDb: -200 },
    { output: { ...output, loadedSha256: second.take } },
    { output: { ...output, takeFrames: 48001 } },
    { output: { ...output, rejected: 3 } },
    { output: { ...output, skips: 1 } },
    { output: { ...output, mix: { ...output.mix, maxDuck: 0.36 } } },
  ])
    assert.throws(() => verifyTakeTrace(simulate(change), expected));
  assert.throws(() =>
    verifyTakeTrace(simulate({}).replace(read, ""), expected),
  );
  assert.throws(() => verifyTakeTrace(trace, expected));
});
