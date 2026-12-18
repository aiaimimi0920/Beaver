import assert from "node:assert/strict";
import { z } from "zod";

type Score = { path: string; sha256: string; bytes: number; offset: number };
type Reference = {
  hashes: Record<string, string>;
  ranges: Score[];
  release: Record<string, unknown>;
};

const hash = z.string().regex(/^[0-9a-f]{64}$/);
const passagePath = "res://music/passage.bmus";
const secondPath = "res://music/second.bmus";
const stall = z.object({
  elapsedUs: z.int().min(1200000),
  advanced: z.int().min(48000),
  reserve: z.int().min(48000),
});
const sceneStall = stall.extend({
  stage: z.enum(["live", "replay"]),
  lead: z.literal(6144),
  consumed: z.int().min(54000),
  skipsBefore: z.literal(0),
  skipsAfter: z.literal(0),
  maxPendingBeats: z.int().min(2).max(32),
});

function checkStalls(host: Record<string, unknown>) {
  const gaps = z.tuple([sceneStall, sceneStall]).parse(host.sceneStalls);
  const run = z.object({ lead: z.literal(6144), reserveFrames: z.int() });
  const passes = {
    live: run.extend({ frames: z.int().positive() }).parse(host.output),
    replay: run.parse(host.replayOutput),
  };
  assert(z.int().parse(host.afterCaptureFrames) > passes.live.frames);
  assert.equal(gaps[0].stage, "live");
  assert.equal(gaps[1].stage, "replay");
  for (const gap of gaps) {
    assert.equal(gap.reserve, gap.advanced);
    assert(passes[gap.stage].reserveFrames >= gap.reserve);
  }
}

const cycle = z.strictObject({
  frames: z.literal(1761280),
  events: z.literal(61),
  beats: z.literal(67),
  score: hash,
  take: hash,
  timeline: hash,
  live: hash,
  replay: hash,
});
const cycles = z.record(z.string(), cycle);
const passageCycles = z.record(
  z.string(),
  cycle.extend({
    frames: z.literal(2293760),
    events: z.literal(37),
  }),
);

function compareCycles(reference: Reference, actual: unknown) {
  const passage = reference.release.score === passagePath;
  const schema = passage ? passageCycles : cycles;
  const windows = schema.parse(reference.release.cycles);
  const wine = schema.parse(actual);
  const names = reference.ranges.map((r) => "res://" + r.path).sort();
  for (const host of [windows, wine]) {
    assert.deepEqual(Object.keys(host).sort(), names, "缺少入包乐谱的长程检查");
    if (passage) {
      assert.deepEqual(names, [passagePath, secondPath]);
      assert.equal(host[passagePath]!.timeline, host[secondPath]!.timeline);
      assert.notEqual(
        host[passagePath]!.live,
        host[secondPath]!.live,
        "改鼓后两版输出不应相同",
      );
    }
  }
  return reference.ranges.map(({ path, sha256 }) => {
    const key = "res://" + path;
    const a = windows[key]!;
    const b = wine[key]!;
    for (const host of [a, b]) {
      assert.equal(host.score, sha256, "长程检查引用了其他乐谱");
      assert.equal(host.live, host.replay, "实演和重放摘要不一致");
    }
    assert.equal(a.take, b.take, "演奏记录不同");
    assert.equal(a.timeline, b.timeline, "节拍时间线不同");
    return {
      path,
      frames: a.frames,
      windows: a.live,
      wine: b.live,
      floatBitExact: a.live === b.live,
    };
  });
}

// Keep the raw result separate from the error bound. This is diagnostic
// evidence for 1024 stereo frames, not a tolerance for the native comparison.
function compareBlock(
  expected: Record<string, unknown>,
  actual: Record<string, unknown>,
) {
  const windows = expected.renderHash;
  const wine = actual.renderHash;
  const valid = (s: unknown) =>
    typeof s === "string" && /^[0-9a-f]{64}$/.test(s);
  assert(valid(windows) && valid(wine), "无效的浮点帧摘要");
  const precision = (value: unknown) => {
    assert(value && typeof value === "object");
    const table = new Map(Object.entries(value));
    for (const bits of [15, 19, 23]) assert(valid(table.get(String(bits))));
    return table;
  };
  const a = precision(expected.precisionHashes);
  const b = precision(actual.precisionHashes);
  const matching = [15, 19, 23].filter(
    (bits) => a.get(String(bits)) === b.get(String(bits)),
  );
  if (windows === wine)
    assert.equal(matching.length, 3, "分档摘要与浮点摘要矛盾");
  const bits = matching.at(-1);
  return {
    windows,
    wine,
    floatBitExact: windows === wine,
    matching,
    maxAbsoluteErrorBound: windows === wine ? 0 : bits ? 2 ** -bits : null,
  };
}

function hostReceipt(header: string, hashes: Reference["hashes"]) {
  const lines = header.split(/\r?\n/);
  const host = lines.find((line) => line.startsWith("ISOLATED "));
  assert(
    host?.includes("wine-") && host.includes("strace"),
    "缺少隔离环境信息",
  );
  assert.deepEqual(
    lines.flatMap((s) => s.match(/^\s*(\w+):\s+\d+/)?.[1] ?? []),
    ["lo"],
  );
  const mounted = lines.flatMap((s) => {
    const m = s.match(/^([0-9a-f]{64})  \/game\/(.+)$/);
    return m ? [[m[2], m[1]]] : [];
  });
  assert.equal(mounted.length, Object.keys(hashes).length);
  assert.deepEqual(
    Object.fromEntries(mounted),
    hashes,
    "隔离环境内的交付文件不一致",
  );
  assert(
    !/ERROR:|SCRIPT ERROR|^strace:/m.test(header),
    "离线游戏或跟踪器报告错误",
  );
  const tag = "BEAVER_MUSIC_OK ";
  const receipts = lines.filter((s) => s.startsWith(tag));
  assert.equal(receipts.length, 1, "须有唯一实际游戏回执");
  const observed = JSON.parse(receipts[0]!.slice(tag.length));
  assert.equal(observed.editor, false);
  return {
    host,
    observed,
    warnings: lines.filter((s) => /^wine:|error:|WARNING:/i.test(s)),
  };
}

function checkHost(header: string, reference: Reference) {
  const { release } = reference;
  const { host, observed, warnings } = hostReceipt(header, reference.hashes);
  const passage = release.score === passagePath;
  // Keep old receipts replayable. Validate each host's stalls against its
  // own generator instead of requiring identical scheduling on Windows/Wine.
  if ("sceneStalls" in release || "sceneStalls" in observed) {
    checkStalls(release);
    checkStalls(observed);
  }
  assert.equal(observed.beats?.length, passage ? 21 : 9);
  assert.equal(observed.replayedBeats, passage ? 21 : 9);
  for (const key of [
    "version",
    "score",
    "sha256",
    "secondSha256",
    "beats",
    "bars",
    "states",
    "sections",
    "quantized",
    "replayedBeats",
  ]) {
    assert(Object.hasOwn(observed, key));
    assert.deepEqual(observed[key], release[key], key);
  }
  if (observed.score === "res://music/stress.bmus") {
    assert(observed.bursts.length >= 6);
    assert.equal(observed.recordedEvents, 2 + 8 * observed.bursts.length);
  } else {
    assert.equal(observed.recordedEvents, release.recordedEvents);
  }
  const runs = [observed];
  if (passage) {
    const revisions = new Map(
      reference.ranges.map((r) => ["res://" + r.path, r.sha256]),
    );
    assert.equal(observed.secondSha256, revisions.get(secondPath));
    runs.push(observed.second);
    for (const [i, run] of runs.entries()) {
      const path = i === 0 ? passagePath : secondPath;
      assert.equal(run.score, path);
      assert.equal(run.sha256, revisions.get(path));
      assert.deepEqual(run.beats, observed.beats);
      assert.deepEqual(run.bars, observed.bars);
      assert.deepEqual(run.sections, [
        ["Harbor", 0],
        ["OpenSea", 548571],
      ]);
      assert.deepEqual(run.states, [
        ["explore", 0],
        ["tension", 548571],
        ["explore", 685714],
      ]);
      assert.equal(run.recordedEvents, 3);
      assert.equal(run.replayedBeats, 21);
      for (const bus of ["music", "ambience", "effects"])
        z.number().positive().parse(run.output.mix[bus]);
    }
  }
  for (const { output, replayOutput, score, sha256 } of runs) {
    assert.equal(output.loadedPath, score);
    assert.equal(output.loadedSha256, sha256);
    for (const pass of [output, replayOutput]) {
      assert.equal(pass.driver, "Dummy");
      assert.equal(pass.skips, 0);
      if (passage) assert.equal(pass.rejected, 0);
      z.number().gt(0.01).lt(1).parse(pass.peak);
    }
    assert.equal(replayOutput.takeFrames, output.frames);
    assert.equal(replayOutput.peak, output.peak);
    assert.deepEqual(replayOutput.mix, output.mix);
  }
  const comparison = compareBlock(release, observed);
  const cycleComparisons = compareCycles(reference, observed.cycles);
  return {
    host,
    observed,
    comparison,
    cycleComparisons,
    floatBitExact:
      comparison.floatBitExact &&
      cycleComparisons.every((c) => c.floatBitExact),
    warnings,
  };
}

// Require actual successful positioned reads of the complete payload. A
// loader mapping of Game.exe or an open() without a read does not qualify.
function coverage(
  score: Score,
  reads: [number, number][],
  starts: Set<number>,
) {
  let end = score.offset;
  let count = 0;
  assert(starts.has(score.offset), "缺少针对谱首的直接读取：" + score.path);
  for (const [at, size] of reads) {
    if (at < score.offset) continue;
    if (at > end) break;
    if (at + size <= end) continue;
    count++;
    end = at + size;
    if (end >= score.offset + score.bytes) return { ...score, count };
  }
  throw new Error("缺少完整的实际读取证据：" + score.path);
}

export function verifyTrace(trace: string, reference: Reference) {
  const first = trace.indexOf("\nTHREAD ");
  assert(first > 0 && trace.endsWith("\nEND_TRACE\n"), "系统调用记录不完整");
  const result = checkHost(trace.slice(0, first), reference);
  return { ...result, ...verifyMusicReads(trace.slice(first + 1), reference) };
}

// Unlike the dynamic score probe, the autoload performs exactly one pinned
// replay. Compare it with the standalone Windows run, not the 9-beat fixture.
export function verifyTakeTrace(trace: string, reference: Reference) {
  const first = trace.indexOf("\nTHREAD ");
  assert(first > 0 && trace.endsWith("\nEND_TRACE\n"), "系统调用记录不完整");
  assert.equal(reference.ranges.length, 1);
  const take = reference.ranges[0]!;
  assert.equal(take.path, "music/opening.btake");
  const result = hostReceipt(trace.slice(0, first), reference.hashes);
  const { observed } = result;
  const { release } = reference;
  assert.equal(observed.completions, 1);
  assert.equal(observed.score, "res://" + take.path);
  assert.equal(observed.sha256, take.sha256);
  assert(observed.leftDb > -80 && observed.rightDb > -80);
  for (const key of [
    "version",
    "completions",
    "score",
    "sha256",
    "beats",
    "bars",
  ]) {
    assert(Object.hasOwn(observed, key));
    assert.deepEqual(observed[key], release[key], key);
  }
  const out = observed.output;
  assert.equal(out.loadedSha256, take.sha256);
  assert.equal(out.loadedPath, observed.score);
  assert.equal(out.driver, "Dummy");
  assert.equal(out.skips, 0);
  assert.equal(out.rejected, 4);
  assert(out.takeFrames > 0 && out.frames >= out.takeFrames);
  assert(out.peak > 0.01 && out.peak < 1 && out.mix.maxDuck > 0);
  const expected = z
    .object({
      takeFrames: z.number().int().positive(),
      peak: z.number(),
      mix: z.object({}).passthrough(),
    })
    .parse(release.output);
  assert.equal(out.takeFrames, expected.takeFrames);
  assert.equal(out.peak, expected.peak);
  assert.deepEqual(out.mix, expected.mix);
  if ("tailStall" in release || "tailStall" in observed) {
    const tail = stall.extend({ from: z.int().nonnegative(), to: z.int() });
    for (const run of [release, observed]) {
      const gap = tail.parse(run.tailStall);
      assert.equal(run.generatorReleased, true);
      assert.equal(gap.reserve, gap.advanced);
      assert(gap.from < expected.takeFrames && gap.to >= expected.takeFrames);
      assert(gap.to <= z.int().parse(run.output.frames));
    }
  }
  return { ...result, ...verifyMusicReads(trace.slice(first + 1), reference) };
}

// Real games need not print the fixed contract's BEAVER_MUSIC_OK receipt.
// Check the system-call evidence independently from any gameplay assertions.
export function verifyMusicReads(
  trace: string,
  reference: Pick<Reference, "hashes" | "ranges">,
) {
  assert(
    /^THREAD \d+\n/.test(trace) && trace.endsWith("\n"),
    "缺少线程跟踪或末行不完整",
  );
  const paths = new Map<string, { reads: number; maps: number }>();
  const reads: [number, number][] = [];
  const starts = new Set<number>();
  let nextRead: { fd: string; at: number; direct: boolean } | undefined;
  for (const line of trace.split("\n")) {
    // Wine can split a single request into several consecutive 4 KiB
    // reads after a seek. Never carry the position across any other
    // operation, descriptor change or thread boundary.
    const position = nextRead;
    nextRead = undefined;
    const seek = line.match(
      /^lseek\((\d+)<\/game\/Game\.exe>, (\d+), SEEK_SET\)\s+= (\d+)$/,
    );
    if (seek && seek[2] === seek[3]) {
      nextRead = { fd: seek[1]!, at: Number(seek[3]), direct: true };
      continue;
    }
    const call = line.match(/^([a-z0-9_]+)\(/)?.[1];
    if (!call) continue;
    if (/^(connect|sendmsg|sendmmsg|sendto)$/.test(call)) {
      assert(!/AF_INET|<(?:TCP|UDP)/.test(line), "出现 IP 通信：" + call);
    }
    assert(
      !["io_uring_setup", "splice", "sendfile", "copy_file_range"].includes(
        call,
      ),
      "有未覆盖的文件传输方式：" + call,
    );
    if (
      !["read", "pread64", "readv", "preadv", "preadv2", "mmap"].includes(call)
    )
      continue;
    const file = line.match(/\d+<(\/[^>]+)>/)?.[1];
    if (!file) continue;
    const size = line.match(/\s+= (\d+)$/)?.[1];
    if (call !== "mmap" && !Number(size)) continue;
    const row = paths.get(file) ?? { reads: 0, maps: 0 };
    if (call === "mmap") row.maps++;
    else row.reads++;
    paths.set(file, row);
    if (call === "pread64" && file === "/game/Game.exe") {
      const offset = line.match(/, (\d+)\)\s+=/)?.[1];
      assert(offset, "无法识别的包内读取偏移");
      starts.add(Number(offset));
      reads.push([Number(offset), Number(size)]);
    } else if (
      position &&
      line.startsWith("read(" + position.fd + "</game/Game.exe>,")
    ) {
      if (position.direct) starts.add(position.at);
      reads.push([position.at, Number(size)]);
      nextRead = {
        fd: position.fd,
        at: position.at + Number(size),
        direct: false,
      };
    }
  }
  for (const file of paths.keys()) {
    assert(
      !/\.(?:wav|ogg|mp[34]|flac|aiff?|m4a|opus|aac|wma|sf[23])$/i.test(file),
      "发现音频资源读取：" + file,
    );
    if (file.startsWith("/game/"))
      assert(Object.hasOwn(reference.hashes, file.slice(6)), file);
  }
  assert(
    paths.get("/game/beaver_music_godot.dll")?.maps,
    "缺少实际的 DLL 映射",
  );
  reads.sort(([a], [b]) => a - b);
  const scores = reference.ranges.map((range) =>
    coverage(range, reads, starts),
  );
  return {
    scores,
    exeReads: reads,
    files: Object.fromEntries(paths),
  };
}
