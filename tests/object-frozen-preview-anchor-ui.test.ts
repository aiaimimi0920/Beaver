import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { VersionFileRows } from "../src/ui/object-preview/ObjectVersionFilePreview";
import { ObjectVersionFile } from "../src/ui/object-preview/object-version-file";
import { ObjectTaskCheckpointFiles } from "../src/ui/object-tasks/ObjectTaskCheckpointFiles";
import { ObjectAttemptFile } from "../src/ui/object-tasks/object-attempt-file";
import { deferred } from "./fixtures/object-attempts";

const sha = "a".repeat(64);
const other = "b".repeat(64);
const scope = { projectId: "project", objectId: "object", versionId: "v1" };
const model = "models/0000.GLB";
const versionFile = (path: string, sha256 = sha) => ({
  path,
  sha256,
  bytes: 123,
  role: "source" as const,
});

test("large frozen version places errors and scene render controls in the selected member row", async () => {
  const files = [
    versionFile(model),
    ...Array.from({ length: 1023 }, (_, index) =>
      versionFile(`assets/t${index}.png`),
    ),
  ];
  const calls: string[] = [];
  const session = new ObjectVersionFile(async (method) => {
    calls.push(method);
    throw new Error("the selected frozen member could not be read");
  });
  const target = { ...scope, path: model, sha256: sha };
  const render = (mode: "file" | "scene", selected = target) =>
    renderToStaticMarkup(
      createElement(VersionFileRows, {
        scope,
        files,
        selection: { mode, target: selected },
        session,
        open: () => {},
        close: () => {},
      }),
    );
  const scene = render("scene");
  const trigger = scene.indexOf("静态模型预览</button>");
  const panel = scene.indexOf('<section aria-label="静态模型预览"');
  assert.ok(trigger !== -1 && panel > trigger);
  assert.equal((scene.slice(trigger, panel).match(/<\/li>/g) ?? []).length, 0);
  assert.ok(
    scene.indexOf("生成静态模型预览</button>") < scene.indexOf("assets/t0.png"),
  );
  assert.equal((scene.match(/aria-expanded="true"/g) ?? []).length, 1);
  const id = scene.match(/aria-expanded="true" aria-controls="([^"]+)"/)?.[1];
  assert.ok(id && scene.includes(`id="${id}"`));
  assert.deepEqual(calls, []);
  assert.doesNotMatch(
    render("scene", { ...target, versionId: "elsewhere" }),
    /aria-label="静态模型预览"/,
  );
  assert.doesNotMatch(
    render("scene", { ...target, sha256: other }),
    /aria-label="静态模型预览"/,
  );

  await session.open(target);
  const body = render("file");
  assert.ok(
    body.indexOf("the selected frozen member could not be read") <
      body.indexOf("assets/t0.png"),
  );
  assert.match(body, /aria-label="冻结版本文件内容"/);
  assert.doesNotMatch(body, /aria-label="静态模型预览"/);
  assert.doesNotMatch(
    render("file", { ...target, objectId: "other" }),
    /the selected frozen member could not be read/,
  );
  assert.deepEqual(calls, ["object.versionFile"]);
});

test("checkpoint preview is directly after the selected row, with exact input/output and no late reopen", async () => {
  const path = "0000.GLB";
  const output = Object.fromEntries([
    [path, other],
    ...Array.from({ length: 99 }, (_, index) => [`t${index}.png`, sha]),
  ]);
  const checkpoints = { input: { [path]: sha }, output };
  const replies: {
    input: unknown;
    pending: ReturnType<typeof deferred<unknown>>;
  }[] = [];
  const viewer = new ObjectAttemptFile(
    { projectId: "project", runId: "run", attemptId: "attempt" },
    (method, input) => {
      assert.equal(method, "objectTask.attemptFile");
      const pending = deferred<unknown>();
      replies.push({ input, pending });
      return pending.promise;
    },
  );
  const render = (source = checkpoints) =>
    renderToStaticMarkup(
      createElement(ObjectTaskCheckpointFiles, {
        checkpoints: source,
        outputCaptured: true,
        viewer,
      }),
    );
  const old = viewer.open("input", path, sha);
  let html = render();
  const selectedRow = html.indexOf(`${path}</td>`);
  const panel = html.indexOf('<section aria-label="冻结文件正文"');
  assert.ok(
    selectedRow !== -1 && panel > selectedRow && panel < html.indexOf("t0.png"),
  );
  assert.equal(
    (html.slice(selectedRow, panel).match(/<\/tr>/g) ?? []).length,
    1,
  );
  assert.match(html, /aria-expanded="true"[^>]*>查看输入/);
  assert.match(html, /正在读取冻结文件/);
  const next = viewer.open("output", path, other);
  html = render();
  assert.match(html, /aria-expanded="true"[^>]*>查看输出/);
  assert.doesNotMatch(html, /aria-expanded="true"[^>]*>查看输入/);
  assert.doesNotMatch(
    render({ ...checkpoints, output: { ...output, [path]: sha } }),
    /冻结文件正文/,
  );
  viewer.cancel();
  for (const { input, pending } of replies)
    pending.resolve({
      request: input,
      byteCount: 3,
      content: { kind: "text", text: "late" },
    });
  await Promise.all([old, next]);
  assert.doesNotMatch(render(), /冻结文件正文|late/);
  const reopening = viewer.open("output", path, other);
  replies[2]!.pending.resolve({
    request: replies[2]!.input,
    byteCount: 5,
    content: { kind: "binary" },
  });
  await reopening;
  html = render();
  assert.match(html, /静态模型预览<\/button>/);
  assert.match(html, /输出：0000\.GLB/);
  assert.equal((html.match(/aria-expanded="true"/g) ?? []).length, 1);
});
