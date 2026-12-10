import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  matchingCheckpointPaths,
  ObjectTaskCheckpointFiles,
} from "../src/ui/object-tasks/ObjectTaskCheckpointFiles";
import { ObjectAttemptFile } from "../src/ui/object-tasks/object-attempt-file";

const a = "a".repeat(64);
const b = "b".repeat(64);
const unchanged = "assets/core/Idle.tscn";
const updated = "assets/UI/Label.gd";
const removed = "assets/old/Label.gd";
const added = "assets/UI/Marker.glb";
const input = { [unchanged]: a, [updated]: a, [removed]: b };
const output = { [unchanged]: a, [updated]: b, [added]: b };
const paths = [unchanged, removed, updated, added];

test("filter finds full Windows-style paths without changing their original identity or sorted order", () => {
  const files = { input, output };
  assert.deepEqual(
    matchingCheckpointPaths(files, paths, "   ASSETS\\ui   ", false),
    [updated, added],
  );
  assert.deepEqual(matchingCheckpointPaths(files, paths, "label.gd", false), [
    removed,
    updated,
  ]);
  assert.deepEqual(
    matchingCheckpointPaths(files, paths, "does-not-exist", false),
    [],
  );
  assert.equal(matchingCheckpointPaths(files, paths, "", false), paths);
});

test("only related known frozen changes pass; equal hashes and unrelated paths do not", () => {
  const files = { input, output };
  assert.deepEqual(matchingCheckpointPaths(files, paths, "", true), [
    removed,
    updated,
    added,
  ]);
  assert.deepEqual(matchingCheckpointPaths(files, paths, "ASSETS\\UI", true), [
    updated,
    added,
  ]);
  assert.deepEqual(matchingCheckpointPaths(files, paths, unchanged, true), []);
});

test("missing checkpoint is not a deletion while a verified empty output is", () => {
  const beforePaths = [unchanged, removed, updated];
  const missing = { input, output: null };
  assert.equal(
    matchingCheckpointPaths(missing, beforePaths, "", true),
    beforePaths,
  );
  assert.deepEqual(matchingCheckpointPaths(missing, beforePaths, "old", true), [
    removed,
  ]);
  assert.deepEqual(
    matchingCheckpointPaths({ input, output: {} }, beforePaths, "", true),
    beforePaths,
  );
});

test("unopened checkpoint disclosures defer both file enumeration and preview mounting", () => {
  let enumerations = 0;
  const observed = (files: Record<string, string>) =>
    new Proxy(files, {
      ownKeys(target) {
        enumerations++;
        return Reflect.ownKeys(target);
      },
    });
  let fileReads = 0;
  const viewer = new ObjectAttemptFile(
    { projectId: "project", runId: "run", attemptId: "attempt" },
    async () => {
      fileReads++;
      throw Error("passive checkpoint render does not read files");
    },
  );
  for (const frozenOutput of [null, observed(output)]) {
    const html = renderToStaticMarkup(
      createElement(ObjectTaskCheckpointFiles, {
        checkpoints: { input: observed(input), output: frozenOutput },
        outputCaptured: frozenOutput !== null,
        viewer,
      }),
    );
    assert.equal(
      html,
      "<details><summary>查看冻结输入/输出文件清单</summary></details>",
    );
  }
  assert.equal(enumerations, 0);
  assert.equal(fileReads, 0);
});
