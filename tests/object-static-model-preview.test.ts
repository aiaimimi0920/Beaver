import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { objectCatalogRecordSchema } from "../src/shared/object-catalog";
import { ObjectScenePreviewContent } from "../src/ui/object-preview/ObjectScenePreview";
import { ObjectVersionFilePreview } from "../src/ui/object-preview/ObjectVersionFilePreview";
import {
  ObjectScenePreview,
  type SceneTarget,
} from "../src/ui/object-preview/object-scene-preview";
import { ObjectAttemptFilePreview } from "../src/ui/object-tasks/ObjectAttemptFilePreview";
import { ObjectAttemptFile } from "../src/ui/object-tasks/object-attempt-file";

const marker = "gltf-static-v1";
const sha256 = "a".repeat(64);
const version = { projectId: "p", objectId: "o", versionId: "v" };
const attempt = { projectId: "p", runId: "stage", attemptId: "attempt" };
const target = { ...version, path: "meshes/ship.GLB", sha256 };

function result(selected: SceneTarget = target, projectConfig = marker) {
  return {
    target: selected,
    sourceDigest: "b".repeat(64),
    projectConfig,
    resolution: { width: 960, height: 540 },
    integrityError: null,
    run: {
      id: "preview",
      projectId: "p",
      kind: "objectPreview",
      status: "completed",
      phase: "completed",
      error: null,
      engineVersion: "native-static",
      runnerVersion: "beaver-gltf-static-v1",
      snapshotId: "snapshot",
      createdAt: "now",
      finishedAt: "then",
      evidence: [{ id: "image", kind: "image", sha256: "c".repeat(64) }],
    },
  };
}

test("version and exact checkpoint file views expose GLB/glTF but not disguised extensions", async () => {
  const paths = [
    target.path,
    "Ship.GlTf",
    "notes.glb.txt",
    "arena.tscn",
    "rig.blend",
  ];
  const object = objectCatalogRecordSchema.parse({
    projectId: version.projectId,
    id: version.objectId,
    name: "Fixture",
    files: [],
    components: [],
    references: [],
    versions: [
      {
        versionId: version.versionId,
        manifest: {
          ...version,
          schemaVersion: 1,
          status: "accepted",
          name: "Fixture",
          components: [],
          references: [],
          files: paths.map((path) => ({
            path,
            role: "source",
            bytes: 42,
            sha256,
          })),
        },
      },
    ],
  });
  const manifestHtml = renderToStaticMarkup(
    createElement(ObjectVersionFilePreview, {
      object,
      version: object.versions[0]!,
    }),
  );
  assert.equal(
    (manifestHtml.match(/>静态模型预览<\/button>/g) ?? []).length,
    2,
  );
  assert.match(manifestHtml, /Godot 场景预览<\/button>/);
  assert.match(manifestHtml, /Blender 三维预览<\/button>/);

  const viewer = new ObjectAttemptFile(attempt, async (_method, input) => ({
    request: input,
    byteCount: 42,
    content: { kind: "binary" },
  }));
  for (const [path, button] of paths.map(
    (file, index) =>
      [
        file,
        [
          "静态模型预览",
          "静态模型预览",
          null,
          "Godot 场景预览",
          "Blender 三维预览",
        ][index],
      ] as const,
  )) {
    await viewer.open("output", path, sha256);
    const attemptHtml = renderToStaticMarkup(
      createElement(ObjectAttemptFilePreview, { session: viewer }),
    );
    if (button) assert.ok(attemptHtml.includes(`>${button}</button>`), path);
    else
      assert.doesNotMatch(
        attemptHtml,
        /(?:静态模型|Blender 三维|Godot 场景)预览<\/button>/,
      );
  }
});

test("unsupported paths do not call render/get and an ordinary scene receipt isn't a static model", async () => {
  const wrongMode = new ObjectScenePreview(target, async () =>
    result(target, "frozen"),
  );
  await wrongMode.refresh();
  assert.equal(wrongMode.getSnapshot().result, null);
  assert.match(wrongMode.getSnapshot().error, /预览模式不匹配/);
  let calls = 0;
  const unsupported = new ObjectScenePreview(
    { ...target, path: "payload.glb.txt" },
    async () => {
      calls++;
      return null;
    },
  );
  await unsupported.refresh();
  await unsupported.render();
  assert.equal(calls, 0);
  const noSha = new ObjectScenePreview(
    { ...target, sha256: "wrong-sha" },
    async () => {
      calls++;
      return null;
    },
  );
  await noSha.render();
  assert.equal(calls, 0);
  assert.match(noSha.getSnapshot().error, /模型 SHA-256 无效/);
});

test("static renders use exact version or attempt path/checkpoint/SHA and reject inconsistent reads", async () => {
  const checkpoint = {
    ...attempt,
    checkpoint: "input" as const,
    path: "meshes/ship.GlTf",
    sha256,
  };
  for (const [prefix, selected, wrongTarget] of [
    ["object.scenePreview", target, { ...target, sha256: "d".repeat(64) }],
    [
      "object.attemptScenePreview",
      checkpoint,
      { ...checkpoint, checkpoint: "output" as const },
    ],
  ] as const) {
    const calls: [string, unknown][] = [];
    let response: unknown = result(selected);
    const session = new ObjectScenePreview(selected, async (method, input) => {
      calls.push([method, input]);
      if (method.endsWith(".run")) return { runId: "preview" };
      return response;
    });
    session.setResolution("720p");
    await session.render();
    assert.deepEqual(
      calls.map(([method]) => method),
      [`${prefix}.run`, `${prefix}.get`],
    );
    assert.deepEqual(calls[0]![1], {
      projectId: "p",
      target: selected,
      requestId: (calls[0]![1] as { requestId: string }).requestId,
      resolution: "720p",
    });
    assert.deepEqual(calls[1]![1], selected);
    assert.equal(session.getSnapshot().result?.run.status, "completed");

    response = result(wrongTarget);
    await session.refresh();
    assert.equal(session.getSnapshot().result, null);
    assert.match(session.getSnapshot().error, /其他版本或尝试/);
    const valid = result(selected);
    response = { ...valid, run: { ...valid.run, projectId: "other" } };
    await session.refresh();
    assert.equal(session.getSnapshot().result, null);
    assert.match(session.getSnapshot().error, /其他项目/);
    response = { ...valid, run: { ...valid.run, kind: "formalAcceptance" } };
    await session.refresh();
    assert.equal(session.getSnapshot().result, null);
    assert.ok(session.getSnapshot().error);
  }
});

test("completed static previews show exclusive read-only image, never interaction or saved frames", async () => {
  const priorWindow = Object.getOwnPropertyDescriptor(globalThis, "window");
  Object.defineProperty(globalThis, "window", {
    configurable: true,
    value: { __TAURI__: {} },
  });
  try {
    let response: unknown = result();
    const session = new ObjectScenePreview(target, async () => response);
    await session.refresh();
    const html = () =>
      renderToStaticMarkup(
        createElement(ObjectScenePreviewContent, { session }),
      );
    assert.match(html(), /静态模型预览：meshes\/ship\.GLB/);
    assert.match(html(), /模型 SHA-256 a{64}/);
    assert.match(html(), /冻结来源 SHA-256 b{64}/);
    assert.match(
      html(),
      /src="http:\/\/beaver-asset\.localhost\/validation\/preview\/image"/,
    );
    assert.match(html(), /不计入验收/);
    assert.doesNotMatch(
      html(),
      /打开交互预览|已保存交互帧|<canvas|重读此预览图|\?v=/,
    );

    const normal = result();
    response = { ...normal, integrityError: "checked evidence is corrupt" };
    await session.refresh();
    assert.match(html(), /checked evidence is corrupt/);
    assert.doesNotMatch(html(), /<img|打开交互预览|已保存交互帧|重读此预览图/);

    response = {
      ...normal,
      run: { ...normal.run, id: "replacement", snapshotId: "new-snapshot" },
    };
    await session.refresh();
    assert.match(html(), /\/validation\/replacement\/image"/);
    assert.doesNotMatch(
      html(),
      /\/validation\/preview\/image|重读此预览图|\?v=/,
    );

    response = { ...normal, run: { ...normal.run, status: "queued" } };
    await session.refresh();
    assert.doesNotMatch(html(), /<img|打开交互预览|已保存交互帧/);
    response = normal;
    await session.refresh();
    assert.match(html(), /<img/);
    response = { ...normal, projectConfig: "minimal-v1" };
    await session.refresh();
    assert.match(html(), /预览模式不匹配/);
    assert.doesNotMatch(html(), /<img/);

    for (const [path, mode] of [
      ["arena.tscn", "frozen"],
      ["rig.blend", "blender-frozen-v1"],
    ] as const) {
      const selected = { ...target, path };
      const traditional = new ObjectScenePreview(selected, async () =>
        result(selected, mode),
      );
      await traditional.refresh();
      const old = renderToStaticMarkup(
        createElement(ObjectScenePreviewContent, { session: traditional }),
      );
      assert.match(old, /打开交互预览/);
      assert.match(old, /aria-label="已保存交互帧"/);
      assert.doesNotMatch(old, /静态模型预览/);
    }
  } finally {
    if (priorWindow) Object.defineProperty(globalThis, "window", priorWindow);
    else Reflect.deleteProperty(globalThis, "window");
  }
});

test("starting a different static capture never displays the previous completed image as current", async () => {
  let release!: () => void;
  let response = result();
  const session = new ObjectScenePreview(target, async (method) => {
    if (method.endsWith(".get")) return response;
    await new Promise<void>((resolve) => {
      release = resolve;
    });
    return { runId: "next" };
  });
  await session.refresh();
  assert.equal(session.getSnapshot().result?.run.id, "preview");
  const pending = session.render();
  assert.equal(session.getSnapshot().result, null);
  assert.match(
    renderToStaticMarkup(createElement(ObjectScenePreviewContent, { session })),
    /正在请求静态模型预览/,
  );
  response = {
    ...response,
    run: { ...response.run, id: "next", status: "queued", evidence: [] },
  };
  release();
  await pending;
  assert.equal(session.getSnapshot().result?.run.id, "next");
  assert.doesNotMatch(
    renderToStaticMarkup(createElement(ObjectScenePreviewContent, { session })),
    /<img|已保存交互帧/,
  );
});
