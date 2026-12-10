import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  TaskResourceVideo,
  taskResourceVideoPath,
  taskResourceVideoStreamUrl,
} from "../src/ui/TaskResources";

const scope = {
  projectId: "project-a",
  taskId: "task-a",
  path: "generated/scene.WEBM",
  revision: 2,
};
const selected = { path: scope.path, origin: "修改", exists: true };
const catalog = { ...scope, items: [selected] };

test("preview authorizes only the exact visible work copy catalog and original WebM spelling", () => {
  assert.equal(taskResourceVideoPath(scope, catalog, true), scope.path);
  assert.equal(taskResourceVideoPath(scope, catalog, false), undefined);
  assert.equal(taskResourceVideoPath(scope, undefined, true), undefined);
  assert.equal(
    taskResourceVideoPath(scope, { ...catalog, taskId: "other" }, true),
    undefined,
  );
  assert.equal(
    taskResourceVideoPath(scope, { ...catalog, projectId: "other" }, true),
    undefined,
  );
  assert.equal(
    taskResourceVideoPath(scope, { ...catalog, revision: 1 }, true),
    undefined,
  );
  assert.equal(
    taskResourceVideoPath(
      scope,
      { ...catalog, items: [{ ...selected, path: "generated/scene.webm" }] },
      true,
    ),
    undefined,
  );
  assert.equal(
    taskResourceVideoPath(
      scope,
      { ...catalog, items: [{ ...selected, exists: false }] },
      true,
    ),
    undefined,
  );
  for (const path of ["movie.webm.txt", "movie.mp4", "text.md"]) {
    const file = { ...selected, path };
    assert.equal(
      taskResourceVideoPath(
        { ...scope, path },
        { ...catalog, items: [file] },
        true,
      ),
      undefined,
    );
  }
});

test("only the canonical native task WebM playback URL adds bounded streaming", () => {
  const url =
    "http://beaver-asset.localhost/task-task-a/画%e5%83%8f/scene.WEBM";
  assert.equal(
    taskResourceVideoStreamUrl(url, true),
    url + "?stream=bounded-webm-v1",
  );
  const versioned = url + "?v=2";
  assert.equal(
    taskResourceVideoStreamUrl(versioned, true),
    versioned + "&stream=bounded-webm-v1",
  );
  assert.equal(taskResourceVideoStreamUrl(versioned, false), versioned);
  for (const legacy of [
    url + "?v=foo",
    url + "?v=2&stream=unknown",
    url + "?v=2&stream=bounded-webm-v1",
    url + "?v=2&other=1",
    url + "?v=2#marker",
    url + ".mp4",
    "beaver-asset://task-task-a/generated/scene.WEBM?v=2",
    "http://beaver-asset.localhost/validation/scene.webm",
    "http://127.0.0.1/task-task-a/scene.webm",
  ])
    assert.equal(taskResourceVideoStreamUrl(legacy, true), legacy);
});

test("the unopened video declares no src or autoplay even with an authorized scoped URL", () => {
  const url =
    "http://beaver-asset.localhost/task-task-a/generated/scene.WEBM?v=2";
  const html = renderToStaticMarkup(
    createElement(TaskResourceVideo, { url, name: scope.path }),
  );
  assert.match(html, /播放视频预览/);
  assert.match(html, /preload="none"/);
  assert.match(html, /<video[^>]+hidden/);
  assert.doesNotMatch(
    html,
    /\bsrc=|\bautoplay\b|beaver-asset\.localhost|bounded-webm-v1/i,
  );
});
