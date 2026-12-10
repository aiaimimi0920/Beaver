import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { DeliveryCandidate } from "../src/shared/asset-delivery";
import { DeliveryFiles } from "../src/ui/asset-task/DeliveryFiles";

function renderFile(path: string) {
  const hash = "a".repeat(64);
  const candidate: DeliveryCandidate = {
    id: "frozen-candidate",
    taskId: "owner-task",
    stageId: "model",
    templateId: "asset",
    templateVersion: 1,
    inputCandidates: [],
    files: { [path]: hash },
    summary: "Model candidate",
    threadId: "test-thread",
    turnId: "test-turn",
    sessionId: null,
    createdAt: "2026-12-09T00:00:00Z",
  };
  const markup = renderToStaticMarkup(
    createElement(DeliveryFiles, {
      candidate,
      projectId: "fixture-project",
      run: async () => assert.fail("rendering a file list must not read bytes"),
    }),
  );
  assert.ok(markup.includes(`<small>SHA-256：${hash}</small>`));
  assert.match(markup, /<button>下载<\/button>/);
  assert.match(markup, /<button type="button">导出全部候选文件<\/button>/);
  assert.doesNotMatch(markup, /<figure/);
  return markup;
}

test("known stage-delivery binaries lead to viewing advice without removing download", () => {
  for (const path of [
    "assets/chair.BLEND",
    "assets/chair.glb",
    "export.gltf",
    "export.bin",
    "scene.fbx",
    "scene.obj",
    "scene.stl",
    "bundle.zip",
    "icons/reference.svg",
  ])
    assert.match(renderFile(path), /<button>查看方式<\/button>/, path);
});

test("supported raster and text still get the original View action", () => {
  for (const path of [
    "v2.0/front.PNG",
    "v2.0/back.jpg",
    "preview.JPEG",
    "preview.webp",
    "NOTES.md",
    "data.json",
    "audit.log",
    "stats.csv",
    "readme.txt",
  ])
    assert.match(renderFile(path), /<button>查看<\/button>/, path);
});

test("named frozen audio offers explicit audition and an independent download", () => {
  for (const path of [
    "dialogue/take-01.WAV",
    "ambience.ogg",
    "voice/v1.2/read.mp3",
    "exports/intro.M4A",
    "master.flac",
  ]) {
    const markup = renderFile(path);
    assert.match(markup, /<button>试听<\/button>/, path);
    assert.doesNotMatch(markup, /<audio|autoplay/i, path);
  }
});

test("extensionless, ambiguous, and unfamiliar historical paths retain the original action", () => {
  for (const path of [
    "assets/README",
    "BUILD.BLEND/part",
    "assets/.blend",
    "assets\\old.glb",
    "legacy.PLY",
    "wav",
    "ambience/.ogg",
    "ambience\\old.wav",
    "voice.mp3/recording",
    "voice.aac",
    "png",
  ])
    assert.match(renderFile(path), /<button>查看<\/button>/, path);
});
