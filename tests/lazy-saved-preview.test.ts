import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { SavedPreviewFrames } from "../src/ui/object-preview/SavedPreviewFrames";

test("saved frames start undisclosed, and a current save shows pending rather than a guessed count", () => {
  const target = {
    projectId: "p",
    objectId: "o",
    versionId: "v",
    path: "scene.tscn",
    sha256: "a".repeat(64),
  };
  const markup = (refresh: number) =>
    renderToStaticMarkup(
      createElement(SavedPreviewFrames, {
        target,
        runId: "r",
        snapshotId: "snapshot",
        refresh,
        visible: true,
      }),
    );
  const closed = markup(0);
  assert.match(closed, /aria-expanded="false"/);
  assert.match(closed, /查看已保存交互帧/);
  assert.doesNotMatch(closed, /正在核对已保存交互帧|已保存交互帧（0 \/ 8）/);
  const requested = markup(1);
  assert.match(requested, /aria-expanded="true"/);
  assert.match(requested, /正在核对已保存交互帧/);
  assert.doesNotMatch(requested, /已保存交互帧（0 \/ 8）/);
});
