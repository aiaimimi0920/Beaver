import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { DocumentEditorState } from "../src/ui/document-read-intent";
import { TakeComparison } from "../src/ui/music/TakeComparison";
import { compareTake, openedTakes } from "../src/ui/music/take-comparison";
import { addMusicDraft } from "../src/ui/music/take-import";
import { fullBacking } from "../src/ui/music/backing-edits";

const score = readFileSync("resources/music/harbor.bmus", "utf8");
const candidate = score.replace("108", "120");
const hash = (text: string) => createHash("sha256").update(text).digest("hex");
const take = {
  format: "beaver.take/1",
  models: "beaver.voices/1",
  engine: "beaver.clock/1",
  frames: 48001,
  rate: 48000,
  seed: 0,
  events: [
    [123, { state: "tension" }],
    [123, { trigger: "pickup" }],
  ],
  source: score,
  revision: hash(score),
};
const raw = JSON.stringify(take);
const variant = { ...take, source: candidate, revision: hash(candidate) };
const packet = (data: unknown) =>
  new TextEncoder().encode(JSON.stringify(data)).buffer;

test("comparison binds the file or draft, opens the exact returned variant and closes without rendering", async () => {
  for (const input of [new File([raw], "夜班.btake"), raw]) {
    const calls: unknown[] = [];
    const pair = await compareTake(input, candidate, {
      async rescore(original, source) {
        assert.equal(original, raw);
        assert.equal(source, candidate);
        return packet(variant);
      },
      async session(request) {
        calls.push(request);
        return request.op === "open"
          ? new Uint32Array([9]).buffer
          : new ArrayBuffer(0);
      },
    });
    assert.deepEqual(pair, {
      original: raw,
      derived: JSON.stringify(variant),
      seconds: 48001 / 48000,
      events: 2,
      oldBpm: 108,
      newBpm: 120,
      identical: false,
    });
    assert.deepEqual(calls, [
      { op: "open", source: pair.derived, replay: true },
      { op: "close", id: 9, save: false },
    ]);
  }
});

test("rescore checks the original and revised voice versions independently", async () => {
  const source = readFileSync("resources/music/rain.bmus", "utf8").replace(
    '"string"',
    '"bowed"',
  );
  const bowed = {
    ...take,
    source,
    revision: hash(source),
    seed: JSON.parse(source).studio.seed,
    models: "beaver.voices/2",
  };
  const data = JSON.parse(source);
  data.performance.backing = fullBacking;
  const arranged = JSON.stringify(data);
  const backing = {
    ...bowed,
    source: arranged,
    revision: hash(arranged),
    models: "beaver.voices/3",
  };
  for (const [a, b] of [
    [take, bowed],
    [bowed, take],
    [bowed, backing],
    [backing, bowed],
    [backing, take],
  ] as const) {
    const swap = (original: typeof take, updated: typeof take) =>
      compareTake(JSON.stringify(original), b.source, {
        rescore: async () => packet(updated),
        session: async (request) =>
          request.op === "open"
            ? new Uint32Array([1]).buffer
            : new ArrayBuffer(0),
      });
    const pair = await swap(a, b);
    assert.equal(pair.derived, JSON.stringify(b));
    await assert.rejects(swap({ ...a, models: b.models }, b), /不符/);
    await assert.rejects(swap(a, { ...b, models: a.models }), /不符/);
  }
});

test("wrong score, altered timestamps, dropped or reordered controls never reach the player", async () => {
  let opened = 0;
  for (const response of [
    new ArrayBuffer(262145),
    new Uint8Array([0xff]).buffer,
    packet(take),
    packet({ ...variant, rate: 44100 }),
    packet({ ...variant, frames: 48002 }),
    packet({ ...variant, models: "other" }),
    packet({ ...variant, events: [] }),
    packet({ ...variant, events: [...take.events].reverse() }),
    packet({
      ...variant,
      events: [[124, { state: "tension" }], take.events[1]],
    }),
  ]) {
    await assert.rejects(
      compareTake(raw, candidate, {
        rescore: async () => response,
        session: async () => opened++,
      }),
    );
  }
  assert.equal(opened, 0);
  await assert.rejects(
    compareTake(raw, candidate, {
      rescore: async () => packet({ ...variant, revision: take.revision }),
      session: async () => {
        throw new Error("演奏乐谱摘要或种子不匹配");
      },
    }),
    /摘要/,
  );
});

test("incompatible recorded bindings and malformed drafts cannot yield a fallback take", async () => {
  let calls = 0;
  const bridge = {
    rescore: async () => {
      calls++;
      throw new Error("第 2 个游戏绑定不存在");
    },
    session: async () => assert.fail(),
  };
  for (const text of ["", "大".repeat(11000), "\uFEFF" + candidate, "\uD800"])
    await assert.rejects(compareTake(raw, text, bridge), /候选乐谱/);
  await assert.rejects(
    compareTake(new File([raw], "wrong.bmus"), candidate, bridge),
    /btake/,
  );
  assert.equal(calls, 0);
  await assert.rejects(compareTake(raw, candidate, bridge), /第 2 个游戏绑定/);
  assert.equal(calls, 1);
});

test("opened records use current drafts; a new comparison does not overwrite the performance or score", () => {
  const path = "music/night.btake";
  const doc = "music/theme.bmus";
  const state: DocumentEditorState = {
    selected: doc,
    read: null,
    documents: {
      [path]: { path, revision: "a", text: "saved" },
      [doc]: { path: doc, revision: "b", text: score },
    },
    drafts: { [path]: raw, [doc]: candidate },
  };
  const takes = openedTakes(state);
  assert.deepEqual(takes, { [path]: raw });
  const html = renderToStaticMarkup(
    createElement(TakeComparison, {
      takes,
      source: candidate,
      input: path,
      select() {},
      capture() {},
      children: () => assert.fail(),
    }),
  );
  assert.match(html, /选择已打开的演奏记录.*night.btake.*核对两版/);
  assert.doesNotMatch(html, /另建对照记录草稿/);
  const proposed = JSON.stringify(variant);
  const next = addMusicDraft(state, proposed, "rescore", "distinct");
  assert.equal(next.selected, "music/rescore-distinct.btake");
  assert.equal(next.documents[next.selected]?.revision, null);
  assert.equal(next.drafts[next.selected], proposed);
  assert.equal(next.drafts[path], raw);
  assert.equal(next.drafts[doc], candidate);
  assert.deepEqual(openedTakes(state), takes);
  assert.equal(
    addMusicDraft(state, raw, "btake", "live").selected,
    "music/take-live.btake",
  );
  assert.equal(
    addMusicDraft(state, score, "bmus", "copy").selected,
    "music/take-copy.bmus",
  );
});
