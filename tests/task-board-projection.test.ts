import assert from "node:assert/strict";
import test from "node:test";
import {
  boardColumns,
  projectTaskBoard,
  taskColumn,
  taskDirection,
  type TaskDirection,
} from "../src/shared/task-board";
import type { Task } from "../src/shared/types";

function task(id: string, patch: Partial<Task> = {}): Task {
  return {
    id,
    title: id,
    prompt: "",
    status: "queued",
    ...patch,
  } as Task;
}

function original(
  tasks: Task[],
  direction: "all" | TaskDirection,
  query: string,
) {
  const visible = tasks.filter(
    (item) =>
      (direction === "all" || taskDirection(item) === direction) &&
      [String(item.title), String(item.prompt)]
        .join("\n")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  return {
    columns: Object.fromEntries(
      boardColumns.map(({ id }) => [
        id,
        visible.filter((item) => taskColumn(item) === id),
      ]),
    ),
    total: visible.length,
  };
}

test("board projections preserve original exact combined search, columns and input ordering", () => {
  const tasks = [
    task("story-a", { title: "Title ", prompt: " Body", direction: "story" }),
    task("visual", {
      title: "伊斯坦布尔 İstanbul & ΟΣ",
      prompt: "有趣的图像",
      status: "running",
      direction: "visual",
    }),
    task("review-a", {
      title: "𐐀",
      prompt: "ΟΣ",
      status: "waitingChildren",
      capability: "review",
    }),
    task("done-a", { title: "第一个", status: "completed", accepted: true }),
    task("review-b", { title: "审查", status: "completed", accepted: false }),
    task("story-b", {
      title: "  Title",
      prompt: "Body ",
      status: "failed",
      direction: "story",
    }),
    task("unknown", {
      title: "ΩΣ",
      prompt: "n\u0307",
      status: "legacy-status" as Task["status"],
    }),
    task("legacy-optional", {
      title: undefined,
      prompt: null as unknown as string,
    }),
    task("explicit-review", {
      prompt: "review only",
      direction: "review",
      status: "rolledBack",
    }),
  ];
  for (const query of [
    "",
    "title",
    "TITLE \n BODY",
    " \n ",
    "  ",
    "body ",
    "title ",
    "\n",
    "İSTANBUL",
    "i\u0307stanbul",
    "ΟΣ",
    "ος",
    "οσ",
    "ΩΣ",
    "𐐨",
    "undefined\nnull",
    "有趣",
    "not found",
  ])
    for (const direction of [
      "all",
      "story",
      "visual",
      "review",
      "audio",
      "general",
    ] as const)
      assert.deepEqual(
        projectTaskBoard(tasks, direction, query),
        original(tasks, direction, query),
        JSON.stringify([direction, query]),
      );
  assert.deepEqual(
    projectTaskBoard(tasks, "all", "").columns.attention.map((item) => item.id),
    ["story-b", "unknown"],
  );
});

test("quiet renders and title hits read no prompt, while filtered body searches and snapshots stay fresh", () => {
  let promptReads = 0;
  const row = task("known", { title: "Exact title", prompt: "old body" });
  const view = new Proxy(row, {
    get(target, key, receiver) {
      if (key === "prompt") promptReads++;
      return Reflect.get(target, key, receiver);
    },
  });
  const tasks = [view];
  assert.equal(projectTaskBoard(tasks, "all", "").total, 1);
  assert.equal(projectTaskBoard(tasks, "all", "TITLE").total, 1);
  assert.equal(projectTaskBoard(tasks, "story", "body").total, 0);
  assert.equal(promptReads, 0);
  assert.deepEqual(projectTaskBoard(tasks, "all", "old body").columns.queued, [
    view,
  ]);
  assert.equal(promptReads, 1);
  row.status = "running";
  row.prompt = "new body";
  assert.equal(projectTaskBoard(tasks, "all", "old body").total, 0);
  assert.deepEqual(projectTaskBoard(tasks, "all", "new body").columns.running, [
    view,
  ]);
});
