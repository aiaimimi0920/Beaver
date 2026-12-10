import assert from "node:assert/strict";
import test from "node:test";
import { productionDependencyTitles } from "../src/ui/object-preview/ObjectProductionTasks";

const label = (ids: string[], titles: ReadonlyMap<string, string>) =>
  ids.map((id) => titles.get(id) ?? id).join("、") || "无";

test("production dependency display keeps source order, first matches and raw missing IDs", () => {
  const stages = [{ dependsOn: ["missing", "two", "one", "empty"] }];
  const titles = productionDependencyTitles(
    [
      { id: "one", title: "第一条" },
      { id: "two", title: "第二条" },
      { id: "one", title: "不显示重复项" },
      { id: "empty", title: "" },
      { id: "unused", title: "不用取用的记录" },
    ],
    stages,
  );
  assert.equal(
    label(stages[0]!.dependsOn, titles),
    "missing、第二条、第一条、",
  );
  assert.equal(label([], titles), "无");
  assert.equal(titles.has("unused"), false);
  assert.equal(titles.has("missing"), false);
});

test("indexing multiple manufacture stages inspects at most one task pass and reads nothing without dependency edges", () => {
  let visits = 0;
  const tasks = Array.from({ length: 109 }, (_, i) => ({
    get id() {
      visits++;
      return "task-" + i;
    },
    title: "阶段 " + i,
  }));
  const stages = Array.from({ length: 8 }, (_, i) => ({
    dependsOn: ["task-90", "task-" + (100 + i), "task-40"],
  }));
  assert.equal(productionDependencyTitles(tasks, [{ dependsOn: [] }]).size, 0);
  assert.equal(visits, 0);
  const titles = productionDependencyTitles(tasks, stages);
  assert.equal(visits, 108);
  assert.equal(titles.size, 10);
  assert.equal(
    label(stages.at(-1)!.dependsOn, titles),
    "阶段 90、阶段 107、阶段 40",
  );
});
