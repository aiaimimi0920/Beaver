import assert from "node:assert/strict";
import test from "node:test";
import {
  blueprintProblems,
  defaultBlueprint,
} from "../src/shared/project-blueprint";
import {
  overviewBlueprint,
  overviewFromPlan,
  resolveOverviewChoiceDraft,
  type ProjectOverview,
} from "../src/shared/project-overview";

const before = () => overviewFromPlan("原名", defaultBlueprint());

test("one independently chosen field leaves all newly arrived project settings intact", () => {
  const original = before();
  const local: ProjectOverview = { ...original, size: "big" };
  const current: ProjectOverview = {
    ...original,
    name: "新名字",
    theme: { mode: "custom", value: "新主题" },
    style: "illustrated",
  };
  const result = resolveOverviewChoiceDraft(original, local, current, "size");
  assert.deepEqual(result, {
    kind: "apply",
    value: { ...current, size: "big" },
  });
  assert.equal(current.size, "indie");
});

test("unmodified or independently converged value never installs a whole stale draft", () => {
  const original = before();
  const current: ProjectOverview = {
    ...original,
    name: "新名字",
    size: "big",
  };
  assert.deepEqual(
    resolveOverviewChoiceDraft(original, original, current, "size"),
    { kind: "unchanged", value: current },
  );
  assert.deepEqual(
    resolveOverviewChoiceDraft(
      original,
      { ...original, size: "big" },
      current,
      "size",
    ),
    { kind: "unchanged", value: current },
  );
  assert.deepEqual(
    resolveOverviewChoiceDraft(
      original,
      { ...original, size: "aaa" },
      current,
      "size",
    ),
    { kind: "conflict" },
  );
});

test("ordered genres and semantic online configuration are compared as their own values", () => {
  const initial = { ...before(), genres: ["visual-novel", "rpg"] };
  const local = { ...initial, genres: ["rpg", "visual-novel"] };
  const current = { ...initial, genres: ["visual-novel", "maze"] };
  assert.deepEqual(
    resolveOverviewChoiceDraft(initial, local, current, "genres"),
    {
      kind: "conflict",
    },
  );
  const configured = {
    ...initial,
    online: { ...initial.online, topology: "host-relay" as const },
  };
  const refreshed = {
    ...initial,
    online: {
      region: initial.online.region,
      serverCount: initial.online.serverCount,
      peakCcu: initial.online.peakCcu,
      playersPerSession: initial.online.playersPerSession,
      topology: initial.online.topology,
      enabled: initial.online.enabled,
    },
  };
  assert.deepEqual(
    resolveOverviewChoiceDraft(initial, configured, refreshed, "online"),
    { kind: "apply", value: { ...refreshed, online: configured.online } },
  );
});

test("the merged proposal carries the latest cross-field rules", () => {
  const original = before();
  const enabled = {
    ...original,
    online: { ...original.online, enabled: true },
  };
  const selected = { ...enabled, genres: ["mmorpg"] };
  const result = resolveOverviewChoiceDraft(
    enabled,
    selected,
    original,
    "genres",
  );
  assert.equal(result.kind, "apply");
  assert.match(
    blueprintProblems(
      overviewBlueprint(result.value, defaultBlueprint()),
    ).join(),
    /需开启在线多人规划/,
  );
});
