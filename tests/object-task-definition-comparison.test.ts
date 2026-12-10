import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { objectTaskDefinitionSchema } from "../src/shared/object-task-revisions";
import {
  changedDefinitionFields,
  ObjectTaskDefinitionComparison,
  ObjectTaskDefinitionView,
} from "../src/ui/object-tasks/ObjectTaskDefinitionComparison";
import { revisionDefinition } from "./fixtures/object-task-revisions";

test("detect whitespace and dependency order exactly, with no mutation or normalization of definitions", () => {
  const before = {
    ...revisionDefinition,
    dependsOn: ["coarse", "independent"],
  };
  const after = {
    ...before,
    acceptance: before.acceptance + " ",
    dependsOn: ["independent", "coarse"],
  };
  const requested = structuredClone(after);
  assert.deepEqual(changedDefinitionFields(before, after), [
    "acceptance",
    "dependsOn",
  ]);
  assert.deepEqual(
    changedDefinitionFields(before, structuredClone(before)),
    [],
  );
  assert.deepEqual(after, requested);

  const html = renderToStaticMarkup(
    createElement(ObjectTaskDefinitionComparison, { before, after }),
  );
  assert.match(html, /变更字段：验收要求、显式依赖（顺序调整）/);
  assert.match(html, /aria-pressed="false"/);
  assert.equal((html.match(/<dt>/g) ?? []).length, 12);
  assert.match(
    html,
    /修订前[^]*?<code>coarse<\/code>[^]*?<code>independent<\/code>/,
  );
  assert.match(
    html,
    /修订后[^]*?<code>independent<\/code>[^]*?<code>coarse<\/code>/,
  );
});

test("existing schema defaults treat an absent planning field as empty but a real plan remains visible", () => {
  const { pendingPlanning: _omitted, ...legacy } = revisionDefinition;
  const before = objectTaskDefinitionSchema.parse(legacy);
  assert.deepEqual(changedDefinitionFields(before, revisionDefinition), []);
  assert.deepEqual(
    changedDefinitionFields(before, {
      ...revisionDefinition,
      pendingPlanning: "Keep planning",
    }),
    ["pendingPlanning"],
  );
  const noop = renderToStaticMarkup(
    createElement(ObjectTaskDefinitionComparison, {
      before,
      after: revisionDefinition,
    }),
  );
  assert.match(noop, /修订前后的任务定义内容一致/);
  assert.doesNotMatch(noop, /只看变更字段/);
  assert.equal((noop.match(/<dt>/g) ?? []).length, 12);

  const standalone = renderToStaticMarkup(
    createElement(ObjectTaskDefinitionView, {
      label: "当前任务定义",
      definition: revisionDefinition,
    }),
  );
  assert.equal((standalone.match(/<dt>/g) ?? []).length, 6);
  assert.doesNotMatch(standalone, /变更摘要|只看变更字段/);
});

test("different dependency membership is not reported as only reordering", () => {
  const before = {
    ...revisionDefinition,
    dependsOn: ["independent", "coarse"],
  };
  const after = { ...before, dependsOn: ["new", "independent"] };
  const html = renderToStaticMarkup(
    createElement(ObjectTaskDefinitionComparison, { before, after }),
  );
  assert.match(html, /变更字段：显式依赖/);
  assert.doesNotMatch(html, /顺序调整/);
  assert.deepEqual(changedDefinitionFields(before, after), ["dependsOn"]);
});
