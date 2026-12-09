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
  const viewer = new ObjectAttemptFile(
    { projectId: "project", runId: "run", attemptId: "attempt" },
    async () => {
      throw Error("passive checkpoint render does not read files");
    },
  );
  const html = renderToStaticMarkup(
    createElement(ObjectTaskCheckpointFiles, {
      checkpoints: missing,
      outputCaptured: false,
      viewer,
    }),
  );
  assert.match(html, /type="checkbox" disabled=""\/>只看新增、修改和删除/);
  assert.match(html, /待冻结/);
  assert.match(html, /尚不可用/);
  assert.doesNotMatch(html, /<td>删除<\/td>/);
});
