import assert from "node:assert/strict";
import test from "node:test";
import { createElement, createRef } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { AssetAnnotation, AssetPick } from "../src/shared/asset-task";
import { AnnotationOverlay } from "../src/ui/asset-task/AnnotationOverlay";

const box: AssetAnnotation = {
  kind: "box",
  points: [
    [0.75, 1],
    [0.25, 0.5],
  ],
};
const brush: AssetAnnotation = {
  kind: "brush",
  points: [
    [0.125, 0.25],
    [0.25, 0.5],
    [0.5, 0.75],
  ],
};
const arrow: AssetAnnotation = {
  kind: "arrow",
  points: [
    [0.5, 0.25],
    [0.75, 0.5],
  ],
};
const pick: AssetPick = {
  frameId: "synthetic-frame",
  objectId: "synthetic-model",
  objectName: "Fixture model",
  instanceId: "synthetic-instance",
  point: [0.5, 0.75],
  local: [0, 0, 1],
  world: [0, 0, 1],
  normal: [0, 0, 1],
  face: 1,
  vertices: 3,
  polygons: 1,
};

function overlay(
  annotations: readonly AssetAnnotation[],
  showDraft = false,
  width = 640,
  height = 360,
) {
  return renderToStaticMarkup(
    createElement(AnnotationOverlay, {
      annotations,
      draftLayer: showDraft ? createRef<SVGGElement>() : undefined,
      pick,
      width,
      height,
    }),
  );
}

test("draft is above committed geometry and behind the hit marker without altering stored pixels", () => {
  const markup = overlay(Object.freeze([box, brush, arrow]), true);
  const boxPosition = markup.indexOf(
    '<rect x="160" y="180" width="320" height="180"',
  );
  const brushPosition = markup.indexOf('points="80,90 160,180 320,270"');
  const arrowPosition = markup.indexOf('points="320,90 480,180"');
  const draftPosition = markup.indexOf(
    'data-draft-layer="" visibility="hidden"',
  );
  const pickPosition = markup.indexOf('transform="translate(320,270)"');
  assert.ok(boxPosition >= 0 && boxPosition < brushPosition);
  assert.ok(brushPosition < arrowPosition && arrowPosition < draftPosition);
  assert.ok(draftPosition < pickPosition);

  const marker = markup.match(/<marker id="([^"]+)"/)?.[1];
  assert.ok(marker);
  assert.equal(markup.match(/<marker /g)?.length, 1);
  assert.ok(markup.includes("data-arrow-marker="));
  assert.ok(markup.includes(`marker-end="url(#${marker})"`));
  assert.equal(overlay([box, brush]).includes("data-draft-layer"), false);
});

test("a different source size still maps immutable marks to the exact new pixels", () => {
  const markup = overlay([box, brush, arrow], false, 1280, 720);
  assert.ok(markup.includes('viewBox="0 0 1280 720"'));
  assert.ok(markup.includes('points="160,180 320,360 640,540"'));
  assert.ok(markup.includes('points="640,180 960,360"'));
  assert.ok(markup.includes('transform="translate(640,540)"'));
});
