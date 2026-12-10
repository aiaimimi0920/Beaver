import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  mayPresentTaskResourceModel,
  TaskResourceModel,
} from "../src/ui/TaskResourceModel";

test("a cold task model needs its pane and document, and a seen model does not launch again", () => {
  assert.equal(mayPresentTaskResourceModel(true, false, false), true);
  for (const [visible, documentHidden, presented] of [
    [false, false, false],
    [true, true, false],
    [true, false, true],
    [false, true, true],
  ] as const)
    assert.equal(
      mayPresentTaskResourceModel(visible, documentHidden, presented),
      false,
    );
});

test("a closed cold resource pane exposes no renderer or model content", () => {
  assert.equal(
    renderToStaticMarkup(
      createElement(TaskResourceModel, {
        visible: false,
        url: "http://beaver-asset.localhost/task-fixture/models/preview.glb",
        fit: true,
      }),
    ),
    "",
  );
});
