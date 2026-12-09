import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { AssetFrame, AssetReference } from "../src/shared/asset-task";
import {
  AssetPreview,
  assetReferenceMode,
  type AssetReferenceMode,
} from "../src/ui/asset-task/AssetPreview";
import { defaultView } from "../src/ui/asset-task/preview-controls";

const id = "task";
const projectId = "project";
const status = {
  connected: true,
  taskId: id,
  projectId,
  sessionId: "fixture-session",
  generation: "generation",
  busyOperation: undefined,
  error: undefined,
};
const frame: AssetFrame = {
  id: "frozen-frame",
  sessionId: status.sessionId,
  generation: status.generation,
  sceneRevision: 1,
  viewRevision: 1,
  capturedAt: 1760000000000,
  width: 320,
  height: 180,
  viewMatrix: [],
  projectionMatrix: [],
};
const saved: AssetReference = {
  id: "previous-observation",
  taskId: id,
  projectId,
  frame,
  pick: null,
  used: false,
  sha256: "b".repeat(64),
};

function render(referenceMode: AssetReferenceMode, finished = false) {
  const original = Object.getOwnPropertyDescriptor(globalThis, "window");
  try {
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: { __TAURI__: {} },
    });
    return renderToStaticMarkup(
      createElement(AssetPreview, {
        id,
        observer: {
          status,
          display: { frame, url: "blob:fixture" },
          error: "",
          view: { current: defaultView },
          changeView: () => assert.fail("rendering does not move preview"),
        },
        finished,
        referenceMode,
        saved,
        locked: false,
        openDelivery: () => assert.fail("rendering does not navigate"),
        freeze: () => assert.fail("rendering does not capture"),
        pick: () => assert.fail("rendering does not pick"),
      }),
    );
  } finally {
    if (original) Object.defineProperty(globalThis, "window", original);
    else Reflect.deleteProperty(globalThis, "window");
  }
}

test("reference workflow requires the actual task and project scope", () => {
  const owner = {
    task: { id, projectId },
    project: { id: projectId },
    asset: { taskId: id, projectId, delivery: null },
  };
  assert.equal(assetReferenceMode(id, owner), "annotate");
  assert.equal(
    assetReferenceMode(id, {
      ...owner,
      asset: {
        ...owner.asset,
        delivery: {
          templateId: "template",
          templateVersion: 1,
          approved: [],
          pending: "candidate",
          history: [],
        },
      },
    }),
    "observe",
  );
  assert.equal(assetReferenceMode("different-task", owner), "unavailable");
  assert.equal(
    assetReferenceMode(id, { ...owner, project: { id: "elsewhere" } }),
    "unavailable",
  );
  assert.equal(
    assetReferenceMode(id, {
      ...owner,
      asset: { ...owner.asset, taskId: "wrong" },
    }),
    "unavailable",
  );
  assert.equal(
    assetReferenceMode(id, {
      ...owner,
      asset: { ...owner.asset, projectId: "wrong" },
    }),
    "unavailable",
  );
});

test("staged work keeps explicit observation and routes edits to stage delivery", () => {
  const page = render("observe");
  assert.match(page, /<button>保存观察画面<\/button>/);
  assert.match(
    page,
    /<button disabled="" aria-pressed="false">三维点选<\/button>/,
  );
  assert.match(page, /<button type="button">前往阶段交付<\/button>/);
  assert.doesNotMatch(page, /定格并标注/);
  assert.match(page, /<button aria-label="拉近观察">/);
});

test("ordinary marking and previously saved finished observations remain available", () => {
  const ordinary = render("annotate");
  assert.match(ordinary, /<button>定格并标注<\/button>/);
  assert.match(ordinary, /<button aria-pressed="false">三维点选<\/button>/);
  assert.match(render("annotate", true), /<button>定格并标注<\/button>/);

  const finishedStage = render("observe", true);
  assert.match(finishedStage, /alt="交付时保存的模型画面"/);
  assert.match(finishedStage, /<button disabled="">保存观察画面<\/button>/);
  assert.match(
    render("unavailable"),
    /<button disabled="">定格并标注<\/button>/,
  );
});
