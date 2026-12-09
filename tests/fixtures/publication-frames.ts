export const publicationFrameFixture = {
  id: "frozen-frame",
  projectId: "p",
  runId: "preview-run",
  snapshotId: "snapshot",
  savedAt: "today",
  source: {
    runId: "preview-run",
    sourceDigest: "source",
    projectConfig: "project.godot",
    target: {
      projectId: "p",
      objectId: "hero",
      versionId: "v1",
      path: "hero.tscn",
      sha256: "b".repeat(64),
    },
  },
  frame: {
    sessionId: "s",
    sequence: 2,
    revision: 1,
    frozen: true,
    width: 64,
    height: 64,
    sha256: "a".repeat(64),
    dataUrl: "data:image/png;base64,AA==",
    engine: "4.4",
    camera: {
      transform: Array.from({ length: 4 }, () => [0, 0, 0]),
      projection: Array.from({ length: 4 }, () => [0, 0, 0, 0]),
      near: 0.1,
      far: 100,
      mode: 0,
    },
  },
  selection: {
    kind: "image-regions",
    sequence: 2,
    sha256: "a".repeat(64),
    regions: [{ x: 0.1, y: 0.2, width: 0.3, height: 0.4, prompt: "move this" }],
    prompt: "keep the rest",
    coordinateSpace: "normalized-image",
    hitCapability: "unavailable",
  },
};

export function scopedPublicationFrame(
  objectId: string,
  frameId = publicationFrameFixture.id,
  runId = publicationFrameFixture.runId,
) {
  return {
    ...publicationFrameFixture,
    id: frameId,
    runId,
    source: {
      ...publicationFrameFixture.source,
      runId,
      target: { ...publicationFrameFixture.source.target, objectId },
    },
  };
}
