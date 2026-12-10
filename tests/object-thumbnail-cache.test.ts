import assert from "node:assert/strict";
import test from "node:test";
import {
  catalogSceneTarget,
  deferredThumbnail,
  readCatalogThumbnail,
} from "../src/ui/object-preview/object-thumbnail-cache";
import { objectCatalogRecordSchema } from "../src/shared/object-catalog";
const target = {
  projectId: "p",
  objectId: "o",
  versionId: "v",
  path: "a.tscn",
  sha256: "a".repeat(64),
};
function result() {
  return {
    target,
    resolution: { width: 1280, height: 720 },
    sourceDigest: "digest",
    projectConfig: "frozen",
    integrityError: null,
    run: {
      id: "r",
      projectId: "p",
      kind: "objectPreview",
      status: "completed",
      phase: "complete",
      error: null,
      engineVersion: "4",
      runnerVersion: "1",
      snapshotId: "s",
      createdAt: "",
      finishedAt: "",
      evidence: [{ id: "e", kind: "image", sha256: "b".repeat(64) }],
    },
  };
}
test("catalog cache uses the latest frozen manifest, never live files or older versions", () => {
  const manifest = {
    schemaVersion: 1,
    projectId: "p",
    objectId: "o",
    versionId: "v",
    status: "captured",
    name: "Scene",
    components: [],
    files: [
      { path: "a.tscn", role: "source", bytes: 10, sha256: target.sha256 },
    ],
    references: [],
  };
  const object = objectCatalogRecordSchema.parse({
    id: "o",
    projectId: "p",
    name: "Scene",
    components: [],
    files: [{ path: "live.tscn", role: "source" }],
    references: [],
    versions: [{ versionId: "v", manifest }],
  });
  assert.deepEqual(catalogSceneTarget(object), target);
  object.versions.push({
    versionId: "new",
    manifest: { ...manifest, versionId: "new", files: [] },
  });
  assert.equal(catalogSceneTarget(object), null);
});
test("cache read verifies target and integrity without starting a render", async () => {
  const signal = new AbortController().signal;
  const methods: string[] = [];
  const cached = await readCatalogThumbnail(
    target,
    async (method) => {
      methods.push(method);
      return result();
    },
    signal,
  );
  assert.equal(cached?.image.id, "e");
  assert.deepEqual(methods, ["object.scenePreview.get"]);
  await assert.rejects(
    readCatalogThumbnail(
      target,
      async () => ({
        ...result(),
        target: { ...target, versionId: "foreign" },
      }),
      signal,
    ),
    /其他版本/,
  );
  await assert.rejects(
    readCatalogThumbnail(
      target,
      async () => ({ ...result(), integrityError: "changed evidence" }),
      signal,
    ),
    /changed evidence/,
  );
  assert.equal(
    await readCatalogThumbnail(
      target,
      async () => ({ ...result(), run: { ...result().run, status: "queued" } }),
      signal,
    ),
    null,
  );
});

test("catalog falls back only to one clear current static model without a scene or authored cover", () => {
  const file = {
    path: "models/finished.GLB",
    role: "authored",
    bytes: 168,
    sha256: "c".repeat(64),
  };
  const scene = { ...file, path: target.path, sha256: target.sha256 };
  function object(
    files: (typeof file)[],
    cover: string | null = null,
    frozenCover: string | null = null,
  ) {
    const manifest = {
      schemaVersion: 1,
      projectId: target.projectId,
      objectId: target.objectId,
      versionId: target.versionId,
      status: "accepted",
      thumbnailPath: frozenCover,
      name: "Model",
      components: [],
      files,
      references: [],
    };
    return objectCatalogRecordSchema.parse({
      id: target.objectId,
      projectId: target.projectId,
      name: "Model",
      thumbnailPath: cover,
      components: [],
      files: [{ path: "live.gltf", role: "source" }],
      references: [],
      versions: [
        {
          versionId: "old",
          manifest: { ...manifest, versionId: "old", files: [file] },
        },
        { versionId: target.versionId, manifest },
      ],
    });
  }
  assert.deepEqual(catalogSceneTarget(object([file])), {
    ...target,
    path: file.path,
    sha256: file.sha256,
  });
  assert.equal(
    catalogSceneTarget(object([{ ...file, path: "models/finished.gltf" }]))
      ?.path,
    "models/finished.gltf",
  );
  assert.deepEqual(
    catalogSceneTarget(object([file, scene], "cover.png")),
    target,
  );
  for (const ambiguous of [
    object([file], "cover.png"),
    object([file], null, "old-cover.png"),
    object([file, { ...file, path: "another.gltf" }]),
    object([file, { ...file, path: "primary.BLEND" }]),
    object([file, { ...file, path: "scene.TSCN" }]),
    object([{ ...file, bytes: 0 }]),
    object([]),
  ]) {
    assert.equal(catalogSceneTarget(ambiguous), null);
  }
});

test("model cache needs the exact version and static format but never starts a render", async () => {
  const selected = {
    ...target,
    path: "models/finished.GLB",
    sha256: "c".repeat(64),
  };
  const current = {
    ...result(),
    target: selected,
    projectConfig: "gltf-static-v1",
    sourceDigest: "d".repeat(64),
  };
  const requests: unknown[] = [];
  const read = (response: unknown) =>
    readCatalogThumbnail(
      selected,
      async (method, input) => {
        requests.push({ method, input });
        return response;
      },
      new AbortController().signal,
    );
  assert.equal((await read(current))?.image.id, "e");
  await assert.rejects(
    read({ ...current, projectConfig: "frozen" }),
    /模式不匹配/,
  );
  await assert.rejects(
    read({ ...current, target: { ...selected, sha256: "f".repeat(64) } }),
    /其他版本/,
  );
  assert.equal(
    await read({ ...current, run: { ...current.run, status: "running" } }),
    null,
  );
  assert.deepEqual(
    requests,
    Array.from({ length: 4 }, () => ({
      method: "object.scenePreview.get",
      input: selected,
    })),
  );
});

test("catalog reads are bounded and disposed queued cards never call the API", async () => {
  const releases: (() => void)[] = [];
  let calls = 0;
  let inflight = 0;
  let maximum = 0;
  const call = async () => {
    calls++;
    inflight++;
    maximum = Math.max(maximum, inflight);
    await new Promise<void>((resolve) => releases.push(resolve));
    inflight--;
    return result();
  };
  const controllers = Array.from({ length: 7 }, () => new AbortController());
  const reads = controllers.map((controller) =>
    readCatalogThumbnail(target, call, controller.signal),
  );
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls, 3);
  controllers[0]!.abort();
  controllers[3]!.abort();
  while (releases.length || inflight) {
    releases.splice(0).forEach((release) => release());
    await new Promise((resolve) => setImmediate(resolve));
  }
  const values = await Promise.all(reads);
  assert.equal(maximum, 3);
  assert.equal(calls, 6);
  assert.equal(values[0], null);
  assert.equal(values[3], null);
});

test("one latest frozen Blender scene gains a cache target without overriding other choices", () => {
  const blend = {
    path: "art/study.blend",
    role: "source",
    bytes: 88_510,
    sha256: "a".repeat(64),
  };
  const blender = { ...target, path: blend.path };
  function object(
    files: (typeof blend)[],
    cover: string | null = null,
    frozenCover: string | null = null,
  ) {
    const manifest = {
      schemaVersion: 1,
      projectId: target.projectId,
      objectId: target.objectId,
      versionId: target.versionId,
      status: "captured",
      name: "Blender study",
      thumbnailPath: frozenCover,
      components: [],
      files,
      references: [],
    };
    return objectCatalogRecordSchema.parse({
      id: target.objectId,
      projectId: target.projectId,
      name: "Blender study",
      thumbnailPath: cover,
      components: [],
      files: [{ path: "mutable-never-previewed.blend", role: "source" }],
      references: [],
      versions: [
        {
          versionId: "older",
          manifest: { ...manifest, versionId: "older", files: [blend] },
        },
        { versionId: target.versionId, manifest },
      ],
    });
  }

  assert.deepEqual(catalogSceneTarget(object([blend])), blender);
  assert.deepEqual(
    catalogSceneTarget(object([blend, { ...blend, path: "art/readme.txt" }])),
    blender,
  );
  assert.deepEqual(
    catalogSceneTarget(
      object([blend, { ...blend, path: target.path }], "cover.png"),
    ),
    target,
  );
  for (const alternative of [
    object([]),
    object([blend], "cover.png"),
    object([blend], null, "frozen-cover.png"),
    object([{ ...blend, bytes: 0 }]),
    object([{ ...blend, path: "art/UPPER.BLEND" }]),
    object([blend, { ...blend, path: "art/another.blend" }]),
    object([blend, { ...blend, path: "art/another.GLB" }]),
    object([blend, { ...blend, path: "art/unknown.TSCN" }]),
  ])
    assert.equal(catalogSceneTarget(alternative), null);
});

test("Blender thumbnails only read a completed receipt for the exact frozen owner and mode", async () => {
  const blender = { ...target, path: "art/study.blend" };
  const current = {
    ...result(),
    target: blender,
    projectConfig: "blender-frozen-v1",
  };
  const calls: unknown[] = [];
  const read = (response: unknown) =>
    readCatalogThumbnail(
      blender,
      async (method, input) => {
        calls.push({ method, input });
        return response;
      },
      new AbortController().signal,
    );
  assert.equal((await read(current))?.image.sha256, "b".repeat(64));
  assert.equal(await read(null), null);
  assert.equal(
    await read({ ...current, run: { ...current.run, status: "running" } }),
    null,
  );
  await assert.rejects(
    read({ ...current, projectConfig: "frozen" }),
    /Blender 缓存模式/,
  );
  await assert.rejects(
    read({ ...current, target: { ...blender, sha256: "c".repeat(64) } }),
    /其他版本/,
  );
  await assert.rejects(
    read({ ...current, run: { ...current.run, projectId: "another" } }),
    /其他项目/,
  );
  await assert.rejects(
    read({ ...current, integrityError: "changed Blender PNG digest" }),
    /changed Blender PNG digest/,
  );
  assert.deepEqual(
    calls,
    Array.from({ length: 7 }, () => ({
      method: "object.scenePreview.get",
      input: blender,
    })),
  );
});

test("a card that scrolls out of view before its slot does not read until it re-enters", async () => {
  const signal = new AbortController().signal;
  const wake: (() => void)[] = [];
  const started: string[] = [];
  let retainedVisible = true;
  const blockers = Array.from({ length: 3 }, (_, index) =>
    readCatalogThumbnail(
      target,
      async (method) => {
        started.push(method);
        await new Promise<void>((done) => wake.push(done));
        return result();
      },
      signal,
      () => index !== 0 || retainedVisible,
    ),
  );
  try {
    assert.equal(wake.length, 3);
    let visible = true;
    let requested = 0;
    const read = () =>
      readCatalogThumbnail(
        target,
        async (method, input) => {
          assert.equal(method, "object.scenePreview.get");
          assert.deepEqual(input, target);
          requested++;
          return result();
        },
        signal,
        () => visible,
      );

    const stale = read();
    visible = false;
    retainedVisible = false;
    assert.equal(requested, 0);
    wake[0]!();
    const retained = await blockers[0];
    assert.ok(retained && retained !== deferredThumbnail);
    assert.equal(retained.image.id, "e");
    assert.equal(await stale, deferredThumbnail);
    assert.equal(requested, 0);

    visible = true;
    const reentered = await read();
    assert.ok(reentered && reentered !== deferredThumbnail);
    assert.equal(reentered.image.id, "e");
    assert.equal(requested, 1);
    assert.deepEqual(started, Array(3).fill("object.scenePreview.get"));
  } finally {
    for (const release of wake) release();
    await Promise.all(blockers);
  }
});
