import assert from "node:assert/strict";
import test from "node:test";
import {
  defaultBlueprint,
  type ProjectBlueprint,
} from "../src/shared/project-blueprint";
import type { Project } from "../src/shared/types";
import { BlueprintDraftWorkspace } from "../src/ui/blueprint-draft-workspace";

function project(id = "fixture-a", blueprintRevision = 7) {
  return {
    id,
    name: id,
    path: "C:/synthetic-only",
    createdAt: "2026-12-09T00:00:00Z",
    blueprint: defaultBlueprint(),
    blueprintRevision,
  } satisfies Project;
}

function priorities(plan: ProjectBlueprint, story: number, graphics: number) {
  return { ...plan, priorities: { ...plan.priorities, story, graphics } };
}

function reverseObjectKeys(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(reverseObjectKeys);
  if (value && typeof value === "object")
    return Object.fromEntries(
      Object.entries(value)
        .reverse()
        .map(([key, next]) => [key, reverseObjectKeys(next)]),
    );
  return value;
}

test("only the submitted draft clears; later edits can be saved exactly once at the acknowledged revision", () => {
  const workspace = new BlueprintDraftWorkspace();
  const p = project();
  workspace.edit(p, priorities(p.blueprint, 4, 3));
  const first = workspace.begin(p);
  assert.ok(first);
  workspace.edit(p, priorities(first.blueprint, 4, 4));
  workspace.discard(p.id);
  assert.equal(workspace.snapshot(p.id).draft?.value.priorities.graphics, 4);
  assert.equal(workspace.begin(p), undefined);
  assert.equal(first.blueprint.priorities.graphics, 3);
  const receipt = {
    ...p,
    blueprintRevision: 8,
    blueprint: reverseObjectKeys(first.blueprint) as ProjectBlueprint,
  };
  assert.equal(workspace.confirm(first, receipt), true);
  assert.equal(workspace.snapshot(p.id).draft?.revision, 8);
  assert.equal(workspace.snapshot(p.id).draft?.value.priorities.graphics, 4);
  assert.equal(workspace.begin(receipt), undefined);
  workspace.finish(first);
  workspace.observe(receipt);
  const second = workspace.begin(receipt);
  assert.ok(second);
  assert.equal(second.expectedRevision, 8);
  assert.equal(second.blueprint.priorities.graphics, 4);
  workspace.finish(first);
  assert.equal(workspace.snapshot(p.id).pending, second);
  assert.equal(workspace.begin(receipt), undefined);
  workspace.confirm(second, {
    ...receipt,
    blueprintRevision: 9,
    blueprint: second.blueprint,
  });
  workspace.finish(second);
  assert.equal(workspace.snapshot(p.id).draft, undefined);
});

test("a failed or unverifiable save keeps the exact old base, and does not clear a different project", () => {
  const workspace = new BlueprintDraftWorkspace();
  const p = project();
  const q = project("fixture-b");
  workspace.edit(p, priorities(p.blueprint, 4, 3));
  const first = workspace.begin(p);
  assert.ok(first);
  workspace.edit(q, priorities(q.blueprint, 1, 2));
  workspace.edit(p, priorities(first.blueprint, 4, 5));
  const bad = { ...q, blueprintRevision: 8, blueprint: first.blueprint };
  assert.throws(() => workspace.confirm(first, bad), /无法核对/);
  assert.throws(
    () => workspace.confirm(first, { ...bad, id: p.id, blueprintRevision: 9 }),
    /无法核对/,
  );
  assert.throws(
    () =>
      workspace.confirm(first, { ...bad, id: p.id, blueprint: q.blueprint }),
    /无法核对/,
  );
  workspace.finish(first);
  assert.equal(workspace.snapshot(p.id).draft?.revision, 7);
  assert.equal(workspace.snapshot(q.id).draft?.value.priorities.graphics, 2);
  const retry = workspace.begin(p);
  assert.ok(retry);
  assert.equal(retry.expectedRevision, 7);
  assert.equal(retry.blueprint.priorities.graphics, 5);
});

test("a newer authoritative revision cannot be overwritten by a delayed legitimate acknowledgement", () => {
  const workspace = new BlueprintDraftWorkspace();
  const p = project();
  workspace.edit(p, priorities(p.blueprint, 4, 3));
  const submitted = workspace.begin(p);
  assert.ok(submitted);
  workspace.edit(p, priorities(submitted.blueprint, 4, 5));
  const advanced = {
    ...p,
    blueprintRevision: 9,
    blueprint: priorities(p.blueprint, 1, 1),
  };
  workspace.observe(advanced);
  workspace.confirm(submitted, {
    ...p,
    blueprintRevision: 8,
    blueprint: submitted.blueprint,
  });
  workspace.finish(submitted);
  assert.equal(workspace.snapshot(p.id).draft?.revision, 8);
  assert.equal(workspace.snapshot(p.id).draft?.value.priorities.graphics, 5);
  assert.equal(workspace.begin(advanced), undefined);
  workspace.discard(p.id);
  assert.equal(workspace.snapshot(p.id).draft, undefined);
  assert.equal(workspace.begin(advanced), undefined);
});

test("the first default save retains post-submit edits even before a global read sees the new revision", () => {
  const workspace = new BlueprintDraftWorkspace();
  const p: Project = {
    ...project(),
    blueprint: undefined,
    blueprintRevision: undefined,
  };
  const first = workspace.begin(p);
  assert.ok(first);
  workspace.edit(p, priorities(first.blueprint, 4, 5));
  workspace.confirm(first, {
    ...p,
    blueprint: first.blueprint,
    blueprintRevision: 1,
  });
  workspace.finish(first);
  const second = workspace.begin(p);
  assert.ok(second);
  assert.equal(second.expectedRevision, 1);
  assert.equal(second.blueprint.priorities.graphics, 5);
});
