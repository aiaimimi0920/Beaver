import assert from "node:assert/strict";
import { test } from "node:test";
import { verifyAttach } from "../src/ui/music/attach-receipt";

test("music attachment requires the exact saved revision, binding and runtime files", () => {
  const path = "music/harbor.bmus";
  const input = { id: "p", path, revision: "a".repeat(64) };
  const changes = [
    "startup.tscn",
    "player.gd",
    "beaver_music.gdextension",
    "beaver_music_godot.dll",
  ].map((name) => ({
    path: `addons/beaver_music/${name}`,
    after: "b".repeat(64),
  }));
  const reply = {
    id: crypto.randomUUID(),
    projectId: "p",
    title: `接入游戏配乐 · ${path}`,
    prompt: "人工接入游戏配乐",
    status: "completed",
    baseline: { [path]: input.revision, "project.godot": "d".repeat(64) },
    changes,
  };
  verifyAttach(input, reply);
  const installed = {
    ...reply,
    baseline: {
      ...reply.baseline,
      ...Object.fromEntries(changes.map((c) => [c.path, c.after])),
    },
    changes: [],
  };
  verifyAttach(input, installed);
  const take = { ...input, path: "music/opening.btake", mode: "take" as const };
  const opening = {
    ...reply,
    title: "接入开场演奏 · music/opening.btake",
    prompt: "人工接入开场演奏",
    baseline: { ...reply.baseline, [take.path]: take.revision },
  };
  verifyAttach(take, opening);
  assert.throws(
    () => verifyAttach({ ...take, mode: "score" }, opening),
    /回执/,
  );
  assert.throws(
    () => verifyAttach({ ...take, revision: "c".repeat(64) }, opening),
    /回执/,
  );
  assert.throws(
    () => verifyAttach(take, { ...opening, prompt: reply.prompt }),
    /回执/,
  );
  assert.throws(
    () =>
      verifyAttach(take, {
        ...opening,
        changes: [
          ...changes,
          { path: "export_presets.cfg", after: "e".repeat(64) },
        ],
      }),
    /回执/,
  );
  for (const bad of [
    { status: "interrupted" },
    { projectId: "q" },
    { title: "other" },
    { baseline: { ...reply.baseline, [path]: "e".repeat(64) } },
    { changes: changes.slice(1) },
    { changes: [...changes, changes[0]] },
    { changes: [...changes, { path: "unrelated.gd", after: "c".repeat(64) }] },
    { changes: [...changes, { path: "project.godot", after: "c".repeat(64) }] },
  ])
    assert.throws(() => verifyAttach(input, { ...reply, ...bad }), /回执/);
});
