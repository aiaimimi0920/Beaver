import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  draftKey,
  restoreEditor,
  scoreTarget,
  stageScoreEdit,
} from "../src/ui/document-drafts";
import { drumOptions, previewDrums } from "../src/ui/music/drum-merge";
import { cycleDrum, scoreGrid } from "../src/ui/music/score-grid";
import {
  compareDrums,
  readCurrentScore,
} from "../src/ui/music/task-comparison";

const original = readFileSync("resources/music/harbor.bmus", "utf8");
const rain = readFileSync("resources/music/rain.bmus", "utf8");
const project = "project";
const path = "music/夜航.bmus";
const key = draftKey(project);
const pair = (original: string, edited: string) => ({
  original,
  edited,
  drums: compareDrums(original, edited),
});
const bytes = (text: string) => new TextEncoder().encode(text).buffer;
function document(text: string) {
  return {
    path,
    text,
    revision: createHash("sha256").update(text).digest("hex"),
  };
}
const disk = document(original.replace("[0, 4, 3]", "[0, 3, 3]"));
const draft = cycleDrum(
  disk.text.replace("[0, 7, 8]", "[0, 6, 8]"),
  4,
  0,
).replace(/\r?\n/g, "\r\n");

function cache(text?: string) {
  const other = {
    base: { path: "other.md", text: "", revision: null },
    text: "别的草稿",
  };
  const items = new Map([
    [
      key,
      JSON.stringify({
        "other.md": other,
        [path]: text === undefined ? undefined : { base: disk, text },
      }),
    ],
  ]);
  return {
    items,
    other,
    getItem: (id: string) => items.get(id) ?? null,
    setItem: (id: string, value: string) => {
      items.set(id, value);
    },
  };
}

test("a mixed task contributes only chosen cells, not its notes or other drums", async () => {
  const full = cycleDrum(cycleDrum(cycleDrum(original, 4, 1), 4, 4), 7, 15);
  const task = pair(original, full.replace("108", "92"));
  assert.equal(task.drums?.onlyDrums, false);
  const options = drumOptions(task, draft);
  const expected = cycleDrum(cycleDrum(draft, 4, 4), 7, 15);
  const bars = scoreGrid(expected)!.bars;
  const { text, drumBars } = await previewDrums(
    options,
    new Set([127, 68]),
    async (source, edits) => {
      assert.equal(source, draft);
      assert.deepEqual(edits, [
        { target: "/bars/4/drums", value: bars[4]!.pattern },
        { target: "/bars/7/drums", value: bars[7]!.pattern },
      ]);
      return bytes(expected);
    },
  );
  assert.equal(text, expected);
  assert.deepEqual(
    drumBars.map((row) => row.steps.map((s) => s.index)),
    [[4], [15]],
  );
  assert.equal(compareDrums(draft, text)?.onlyDrums, true);
});

test("v2: already present and conflicting hits cannot enter the batch even via select all", async () => {
  const after = cycleDrum(cycleDrum(cycleDrum(rain, 2, 0), 2, 1), 2, 2);
  const current = cycleDrum(cycleDrum(cycleDrum(rain, 2, 0), 2, 1), 2, 1);
  const options = drumOptions(pair(rain, after), current);
  assert.equal(options.conflicts, 1);
  assert.deepEqual(options.available, [34]);
  for (const keys of [[], [32, 34], [33, 34], [34, 35]]) {
    await assert.rejects(
      previewDrums(options, new Set(keys), async () => assert.fail()),
      /请选择/,
    );
  }
  const expected = cycleDrum(current, 2, 2);
  const result = await previewDrums(
    options,
    new Set(options.available),
    async () => bytes(expected),
  );
  assert.equal(result.text, expected);
  assert.deepEqual(drumOptions(pair(rain, after), expected).available, []);
});

test("section shifts, missing bars, ambiguous fields and unrelated native changes are refused", async () => {
  const after = cycleDrum(cycleDrum(rain, 4, 8), 4, 9);
  const task = pair(rain, after);
  const moved = rain.replace("porch", "new_intro");
  const shorter = JSON.parse(original);
  shorter.bars.pop();
  assert.throws(
    () =>
      drumOptions(
        pair(original, cycleDrum(original, 0, 2)),
        JSON.stringify(shorter),
      ),
    /布局/,
  );
  assert.throws(() => drumOptions(task, moved), /布局/);
  assert.throws(() => drumOptions(pair(moved, after), rain), /布局/);
  assert.throws(
    () => drumOptions(task, rain.replace('"bpm"', '"bpm": 120, "bpm"')),
    /重复/,
  );
  assert.throws(
    () => drumOptions(task, rain.replace('"drums"', '"missing"')),
    /16 格/,
  );
  const options = drumOptions(task, rain);
  const all = new Set(options.available);
  for (const packet of [
    null,
    bytes(rain),
    bytes(after + " "),
    bytes(after.replace("108", "109")),
    new Uint8Array([0xff]).buffer,
  ]) {
    await assert.rejects(previewDrums(options, all, async () => packet));
  }
  await assert.rejects(
    previewDrums(options, all, async () => {
      throw new Error("compile failed");
    }),
    /compile failed/,
  );
  const result = await previewDrums(options, all, async (_, edits) => {
    assert.equal(edits.length, 1);
    return bytes(after);
  });
  assert.equal(result.text, after);
});

test("current document is hash checked; preview never stages, explicit staging retains the disk baseline", async () => {
  for (const invalid of [
    null,
    { ...disk, path: "other" },
    { ...disk, text: draft },
    { ...disk, revision: null },
    document("中".repeat(11000)),
  ])
    await assert.rejects(readCurrentScore(path, invalid), /无法核对/);
  for (const source of [undefined, draft]) {
    const storage = cache(source);
    const before = storage.getItem(key);
    const target = scoreTarget(
      storage,
      project,
      await readCurrentScore(path, disk),
    );
    assert.equal(target.text, source ?? disk.text);
    const options = drumOptions(
      pair(original, cycleDrum(original, 4, 1)),
      target.text,
    );
    const expected = cycleDrum(target.text, 4, 1);
    const result = await previewDrums(options, new Set([65]), async () =>
      bytes(expected),
    );
    assert.equal(storage.getItem(key), before);
    const focus = stageScoreEdit(storage, project, disk, target, result.text);
    const { editor } = restoreEditor(key, focus, storage);
    assert.equal(editor.selected, path);
    assert.deepEqual(editor.documents[path], disk);
    assert.equal(editor.drafts[path], expected);
    assert.deepEqual(
      JSON.parse(storage.getItem(key)!)["other.md"],
      storage.other,
    );
  }
});

test("late replies cannot rebase, replace newer drafts or ignore cache failures", () => {
  const storage = cache(draft);
  const target = scoreTarget(storage, project, disk);
  const result = cycleDrum(draft, 4, 1);
  const commit = () => stageScoreEdit(storage, project, disk, target, result);
  const before = storage.getItem(key);
  assert.throws(
    () => stageScoreEdit(storage, "other", disk, target, result),
    /项目/,
  );
  assert.throws(
    () => stageScoreEdit(storage, project, document(original), target, result),
    /版本已变/,
  );
  assert.throws(
    () =>
      stageScoreEdit(
        {
          ...storage,
          setItem() {
            throw new Error("quota");
          },
        },
        project,
        disk,
        target,
        result,
      ),
    /quota/,
  );
  assert.equal(storage.getItem(key), before);
  for (const base of [
    { ...disk, path: "elsewhere" },
    { ...disk, revision: null },
    document(original),
    { ...disk, text: original },
  ]) {
    storage.setItem(key, JSON.stringify({ [path]: { base, text: draft } }));
    assert.throws(() => scoreTarget(storage, project, disk), /不一致/);
    assert.throws(commit, /不一致/);
  }
  for (const changed of [
    cache(draft + " ").getItem(key)!,
    "{}",
    "bad",
    "null",
  ]) {
    storage.setItem(key, changed);
    assert.throws(commit);
    assert.equal(storage.getItem(key), changed);
  }
});
