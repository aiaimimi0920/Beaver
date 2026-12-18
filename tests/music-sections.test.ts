import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  editSection,
  sectionPanel,
  sectionPlan,
  type SectionChange,
} from "../src/ui/music/section-edits";
import { SectionControls } from "../src/ui/music/SectionControls";

const base = readFileSync("resources/music/rain.bmus", "utf8");
const data = JSON.parse(base);
data.performance.bindings = [
  { signal: "courtyard", section: "courtyard", cue: "step" },
  { signal: "enter", section: "clouds" },
];
const source = JSON.stringify(data);
const packet = (text: string) => new TextEncoder().encode(text).buffer;
const noHost = async () => assert.fail("invalid request sent to native editor");

test("rename preserves signals, track indices, jump bar and every unrelated field", async () => {
  const op = {
    kind: "renameSection",
    from: "courtyard",
    to: "bridge",
  } as const;
  const draft = JSON.parse(source);
  const p = draft.performance;
  p.sections[1].name = p.tracks[1].section = p.bindings[0].section = "bridge";
  const result = JSON.stringify(draft, null, 2).replaceAll("\n", "\r\n");
  const plan = sectionPlan(sectionPanel(source)!, op);
  assert.equal(plan.needsConsent, false);
  assert.deepEqual(plan.references, [
    "第 2 轨：courtyard · 第 3–4 小节 → bridge · 第 3–4 小节",
    "courtyard 跳转：courtyard · 第 3 小节 → bridge · 第 3 小节",
  ]);
  assert.equal(
    await editSection(source, op, false, async (text, edits) => {
      assert.equal(text, source);
      assert.deepEqual(edits, [
        { renameSection: { from: "courtyard", to: "bridge" } },
      ]);
      return packet(result);
    }),
    result,
  );
  p.bindings[0].signal = "bridge";
  await assert.rejects(
    editSection(source, op, false, async () => packet(JSON.stringify(draft))),
    /不符/,
  );
});

test("split and merge require consent for a shorter or wider exclusive track, not for an unchanged start", async () => {
  const split = {
    kind: "splitSection",
    name: "courtyard",
    firstBars: 1,
    newName: "out",
  } as const;
  const plan = sectionPlan(sectionPanel(source)!, split);
  assert.deepEqual(plan.references, [
    "第 2 轨：courtyard · 第 3–4 小节 → courtyard · 第 3 小节",
  ]);
  assert.equal(plan.needsConsent, true);
  await assert.rejects(editSection(source, split, false, noHost), /确认/);
  const draft = JSON.parse(source);
  draft.performance.sections.splice(
    1,
    1,
    { name: "courtyard", bars: 1 },
    { name: "out", bars: 1 },
  );
  const next = await editSection(source, split, true, async (_, edits) => {
    assert.deepEqual(edits, [
      {
        splitSection: {
          name: "courtyard",
          firstBars: 1,
          newName: "out",
          allowChange: true,
        },
      },
    ]);
    return packet(JSON.stringify(draft));
  });
  const merge = {
    kind: "mergeSections",
    left: "courtyard",
    right: "out",
  } as const;
  await assert.rejects(editSection(next, merge, false, noHost), /确认/);
  assert.equal(
    await editSection(next, merge, true, async () => packet(source)),
    source,
  );
  const quiet = sectionPlan(sectionPanel(source)!, {
    ...split,
    name: "clouds",
  });
  assert.equal(quiet.needsConsent, false);
  assert.deepEqual(quiet.references, []);
});

test("merge redirects the right jump and track while resizing only shifts their ranges", async () => {
  const pair = { left: "porch", right: "courtyard" };
  const merge = { kind: "mergeSections", ...pair } as const;
  const plan = sectionPlan(sectionPanel(source)!, merge);
  assert.deepEqual(plan.references, [
    "第 2 轨：courtyard · 第 3–4 小节 → porch · 第 1–4 小节",
    "courtyard 跳转：courtyard · 第 3 小节 → porch · 第 1 小节",
  ]);
  const merged = JSON.parse(source);
  merged.performance.sections.splice(0, 2, { name: "porch", bars: 4 });
  merged.performance.tracks[1].section =
    merged.performance.bindings[0].section = "porch";
  await editSection(source, merge, true, async () =>
    packet(JSON.stringify(merged)),
  );
  const resize = { kind: "resizeSections", ...pair, firstBars: 3 } as const;
  const moved = JSON.parse(source);
  moved.performance.sections[0].bars = 3;
  moved.performance.sections[1].bars = 1;
  await assert.rejects(editSection(source, resize, false, noHost), /确认/);
  await editSection(source, resize, true, async (_, edits) => {
    assert.deepEqual(edits, [
      { resizeSections: { ...pair, firstBars: 3, allowChange: true } },
    ]);
    return packet(JSON.stringify(moved));
  });
  moved.performance.tracks = [];
  assert.deepEqual(
    sectionPlan(sectionPanel(JSON.stringify(moved))!, merge).references,
    ["courtyard 跳转：courtyard · 第 4 小节 → porch · 第 1 小节"],
  );
  await assert.rejects(
    editSection(JSON.stringify(moved), merge, false, noHost),
    /确认/,
  );
});

test("bare v2 can name or divide main, invalid names and boundaries never reach the host", async () => {
  const score = JSON.parse(base);
  delete score.performance;
  const text = JSON.stringify(score);
  const first = sectionPanel(text)!;
  assert.equal(first.first, true);
  assert.deepEqual(first.sections, [
    { first: 1, last: 8, bars: 8, name: "main" },
  ]);
  const op = {
    kind: "splitSection",
    name: "main",
    firstBars: 3,
    newName: "chorus",
  } as const;
  score.performance = {
    intensity: 100,
    sections: [
      { name: "main", bars: 3 },
      { name: "chorus", bars: 5 },
    ],
    tracks: [],
    cues: [],
  };
  await editSection(text, op, false, async (_, edits) => {
    assert.deepEqual(edits, [
      { splitSection: { name: "main", firstBars: 3, newName: "chorus" } },
    ]);
    return packet(JSON.stringify(score));
  });
  for (const newName of ["all", "", "main", "end!", "a".repeat(25)])
    await assert.rejects(editSection(text, { ...op, newName }, false, noHost));
  for (const firstBars of [0, 1.5, 8, 9])
    await assert.rejects(
      editSection(text, { ...op, firstBars }, false, noHost),
    );
  const bad: SectionChange[] = [
    { kind: "mergeSections", left: "porch", right: "clouds" },
    { kind: "resizeSections", left: "porch", right: "courtyard", firstBars: 2 },
    { kind: "mergeSections", left: "clouds", right: "courtyard" },
  ];
  for (const change of bad)
    await assert.rejects(editSection(source, change, true, noHost));
  score.performance = null;
  assert.equal(sectionPanel(JSON.stringify(score)), undefined);
  assert.equal(
    sectionPanel(readFileSync("resources/music/harbor.bmus", "utf8")),
    undefined,
  );
});

test("read-only sections remain navigable but cannot edit; last has no right neighbour", () => {
  const show = (edit: boolean) =>
    renderToStaticMarkup(
      createElement(SectionControls, {
        source,
        bar: 6,
        locate: () => {},
        change: edit ? () => {} : undefined,
      }),
    );
  const saved = Object.getOwnPropertyDescriptor(globalThis, "window");
  try {
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: { beaver: { music: { edit: noHost } } },
    });
    const read = show(false);
    assert.match(read, /clouds · 第 5–8 小节/);
    assert.match(read, /porch · 第 1–2 小节/);
    assert.doesNotMatch(read, /乐段操作|应用乐段到草稿/);
    const active = show(true);
    assert.match(active, /value="mergeSections" disabled=""/);
    assert.match(active, /应用乐段到草稿/);
  } finally {
    if (saved) Object.defineProperty(globalThis, "window", saved);
    else Reflect.deleteProperty(globalThis, "window");
  }
});
