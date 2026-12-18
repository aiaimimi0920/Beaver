import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { TaskConversationFiles } from "../src/ui/TaskConversationControls";
import { MusicPreview } from "../src/ui/music/MusicPreview";
import { cycleDrum } from "../src/ui/music/score-grid";
import {
  draftKey,
  restoreEditor,
  stageTaskScore,
} from "../src/ui/document-drafts";
import { editSelectedDocument } from "../src/ui/document-read-intent";
import {
  comparisons,
  compareDrums,
  readComparison,
} from "../src/ui/music/task-comparison";

const original = readFileSync("resources/music/harbor.bmus", "utf8");
const edited = cycleDrum(cycleDrum(cycleDrum(original, 4, 1), 4, 4), 7, 15);
function snapshot(text: string) {
  return { text, revision: createHash("sha256").update(text).digest("hex") };
}
const task = {
  id: "task-a",
  projectId: "project-a",
  status: "rolledBack",
} as const;
const path = "music/试曲.bmus";
const pair = {
  id: task.id,
  projectId: task.projectId,
  path,
  before: snapshot(original),
  after: snapshot(edited),
};
const change = {
  path,
  before: pair.before.revision,
  after: pair.after.revision,
};
const intent = { id: task.id, projectId: task.projectId, ...change };

test("only journaled score edits can be reviewed, including conflicts and rollback", () => {
  const changes = [
    { path, before: change.before },
    { path, after: change.after },
    { ...change, path: "t.btake" },
    { ...change, path: "t.bmus.wav" },
    { ...change, after: change.before },
    change,
  ];
  for (const status of ["completed", "conflict", "rolledBack"] as const)
    assert.deepEqual(comparisons({ ...task, status }, changes), [intent]);
  for (const status of [
    "running",
    "failed",
    "interrupted",
    "awaitingInput",
  ] as const)
    assert.deepEqual(comparisons({ ...task, status }, changes), []);
});

test("verified snapshots preserve the exact drum grid, hit and bar indices", async () => {
  assert.deepEqual(await readComparison(intent, pair), {
    original,
    edited,
    drums: {
      bars: [
        {
          bar: 4,
          steps: [
            { index: 1, before: ".", after: "k" },
            { index: 4, before: "s", after: "h" },
          ],
        },
        { bar: 7, steps: [{ index: 15, before: "h", after: "." }] },
      ],
      cells: 3,
      onlyDrums: true,
    },
  });
});

test("either frozen score starts as an independent, editable, create-only document", async () => {
  const key = draftKey(task.projectId);
  const existing = {
    base: { path, text: original, revision: change.before },
    text: original + " ",
  };
  const items = new Map([[key, JSON.stringify({ [path]: existing })]]);
  const storage = {
    getItem: (k: string) => items.get(k) ?? null,
    setItem: (k: string, v: string) => {
      items.set(k, v);
    },
  };
  const { original: a, edited: b } = await readComparison(intent, pair);
  const before = stageTaskScore(storage, task.projectId, intent, "before", a);
  const after = stageTaskScore(storage, task.projectId, intent, "after", b);
  assert.match(before, /^music\/task-before-[a-f0-9-]+\.bmus$/);
  assert.match(after, /^music\/task-after-[a-f0-9-]+\.bmus$/);
  const { editor } = restoreEditor(key, after, storage);
  assert.equal(editor.selected, after);
  assert.deepEqual(editor.documents[after], {
    path: after,
    revision: null,
    text: "",
  });
  assert.deepEqual(editor.drafts, {
    [before]: original,
    [after]: edited,
    [path]: existing.text,
  });
  const changed = editSelectedDocument(editor, after, cycleDrum(edited, 1, 0));
  assert.notEqual(changed.drafts[after], edited);
  assert.equal(changed.drafts[before], original);
  assert.equal(changed.drafts[path], existing.text);
  assert.equal(restoreEditor(key, undefined, storage).editor.selected, "");
  assert.equal(
    restoreEditor(draftKey("other"), after, storage).editor.selected,
    "",
  );
  assert.throws(
    () => stageTaskScore(storage, "other", intent, "after", b),
    /项目已切换/,
  );
  assert.equal(items.size, 1);
});

test("opening a snapshot never replaces unreadable or colliding drafts or ignores quota failure", () => {
  const id = "40c145fa-d87b-48ce-82c6-551d67736c0a";
  const duplicate = "music/task-after-" + id + ".bmus";
  const draft = {
    base: { path: duplicate, revision: null, text: "" },
    text: "edited",
  };
  const storage = {
    getItem: () => JSON.stringify({ [duplicate]: draft }),
    setItem: () => {
      throw new Error("quota");
    },
  };
  const create = () =>
    stageTaskScore(storage, task.projectId, intent, "after", edited, id);
  assert.throws(create, /冲突/);
  storage.getItem = () => "invalid";
  assert.throws(create, SyntaxError);
  assert.equal(
    restoreEditor(draftKey(task.projectId), duplicate, storage).unreadable,
    true,
  );
  storage.getItem = () => "{}";
  assert.throws(create, /quota/);
});

test("edits outside changed drum strings never count as a drum-only patch", () => {
  for (const source of [
    edited.replace("[0, 4, 3]", "[0, 5, 3]"),
    edited.replace("53", "54"),
    edited.replace("[0, 7, 8]", "[0, 6, 8]"),
    edited.replace("  ", " \t"),
    edited.replace(/\r?\n/g, "\n\n"),
    edited + " ",
  ]) {
    const diff = compareDrums(original, source);
    assert.equal(diff?.cells, 3);
    assert.equal(diff.onlyDrums, false);
  }
  assert.deepEqual(compareDrums(original, original + " "), {
    bars: [],
    cells: 0,
    onlyDrums: false,
  });
  const shorter = JSON.parse(original);
  shorter.bars.pop();
  for (const source of [
    JSON.stringify(shorter),
    original.replace('"drums"', '"other"'),
    original.replace("k.h.", "\\u006b.h."),
    "OggS",
  ])
    assert.equal(compareDrums(source, edited), undefined);
});

test("the receipt must match the selected project, task, path, hashes and both texts", async () => {
  for (const raw of [
    null,
    { ...pair, projectId: "another" },
    { ...pair, id: "another" },
    { ...pair, path: "other.bmus" },
    { ...pair, status: "completed" },
    { ...pair, after: { ...pair.after, bytes: 42 } },
    { ...pair, before: pair.after, after: pair.before },
    { ...pair, before: { ...pair.before, text: original + " " } },
    { ...pair, after: { ...pair.after, text: original } },
  ])
    await assert.rejects(readComparison(intent, raw), /回执无效|版本不符/);
  await assert.rejects(
    readComparison({ ...intent, before: "a".repeat(64) }, pair),
    /版本不符/,
  );
  for (const text of [
    "大".repeat(11000),
    " ".repeat(32769),
    "\uFEFF" + edited,
    "\uD800",
    edited + "\0",
  ]) {
    const after = snapshot(text);
    await assert.rejects(
      readComparison({ ...intent, after: after.revision }, { ...pair, after }),
    );
  }
});

test("a visible task page offers the right scores; review starts read-only on the first modified bar", () => {
  const saved = Object.getOwnPropertyDescriptor(globalThis, "window");
  Object.defineProperty(globalThis, "window", {
    value: { beaver: { music: {} } },
    configurable: true,
  });
  try {
    const changes = Array.from({ length: 5 }, (_, i) => ({ path: i + ".txt" }));
    const page = (currentFilePage: number, paneVisible: boolean) =>
      renderToStaticMarkup(
        createElement(TaskConversationFiles, {
          task: {
            ...task,
            conflicts: [],
            changes: [...changes, change, { ...change, path: "b.bmus" }],
          },
          keep: [],
          setKeep() {},
          currentFilePage,
          paneVisible,
          fileCount: 2,
          setFilePage() {},
          setRollback() {},
        }),
      );
    assert.doesNotMatch(page(0, true), /对比乐谱改动/);
    assert.doesNotMatch(page(1, false), /对比乐谱改动/);
    assert.match(
      page(1, true),
      /要对比的任务乐谱.*试曲.bmus.*b.bmus.*对比乐谱改动/,
    );
    const props = { text: edited, baseline: original };
    const review = renderToStaticMarkup(
      createElement(MusicPreview, {
        ...props,
        taskReview: { drumBars: compareDrums(original, edited)!.bars },
      }),
    );
    assert.match(review, /从第 5 小节试听/);
    assert.match(review, /aria-pressed="true">紧张/);
    assert.match(review, /切到任务前.*任务后 ·/);
    assert.equal(review.match(/disabled=""[^>]+data-hit=/g)?.length, 16);
    assert.equal(review.match(/data-changed="true"/g)?.length, 2);
    assert.match(review, /第 2 格 休止 → 底鼓，第 5 格 军鼓 → 镲/);
    const draft = renderToStaticMarkup(
      createElement(MusicPreview, { ...props, change() {} }),
    );
    assert.match(draft, /对比已保存版.*草稿 ·/);
    assert.doesNotMatch(draft, /任务前|鼓点有改动|disabled=""[^>]+data-hit=/);
  } finally {
    if (saved) Object.defineProperty(globalThis, "window", saved);
    else Reflect.deleteProperty(globalThis, "window");
  }
});
