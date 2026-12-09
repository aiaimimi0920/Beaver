import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { PublicationFramePicker } from "../src/ui/object-tasks/PublicationFramePicker";
import { ObjectPublicationFollowup } from "../src/ui/object-tasks/object-publication-followup";
import { parsePublicationFrameChoices } from "../src/ui/object-tasks/publication-frame-evidence";
import type {
  PreviewFrameReference,
  PublicationOperation,
} from "../src/shared/object-publication";
import { scopedPublicationFrame } from "./fixtures/publication-frames";
import { deferred } from "./fixtures/object-attempts";

const publication = {
  state: "published",
  versionId: "v1",
  request: { projectId: "p", requestId: "pub", target: { objectId: "hero" } },
} as PublicationOperation;
const a = { runId: "preview-run", frameId: "first" };
const b = { runId: "preview-run-two", frameId: "same-id" };
const c = { runId: "preview-run-three", frameId: "same-id" };
const old = { runId: "archived-run", frameId: "not-in-recent-menu" };
const scope = { projectId: "p", publicationRequestId: "pub" };
const menu = {
  schemaVersion: 1,
  status: "unverifiedChoices",
  ...scope,
  versionId: "v1",
  objectId: "hero",
  choices: [a, b, c].map((ref) => ({
    ...ref,
    path: "hero.tscn",
    savedAt: "2026-12-05T16:05:00Z",
    regionCount: 1,
  })),
};
const frame = (ref: PreviewFrameReference) =>
  scopedPublicationFrame("hero", ref.frameId, ref.runId);
const completeDraft = {
  title: "Refine the idle animation",
  feedback: "Keep the restrained pose",
  acceptance: "Compare the pause at the end",
};

function store() {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => {
      data.set(key, value);
    },
  };
}

function render(session: ObjectPublicationFollowup) {
  return renderToStaticMarkup(
    createElement(PublicationFramePicker, { session }),
  );
}

test("publication picker loads only strictly scoped advisory choices before explicit selection", async () => {
  const methods: string[] = [];
  const session = new ObjectPublicationFollowup(
    publication,
    async (method, input) => {
      methods.push(method);
      assert.equal(method, "objectTask.publicationFrameChoices");
      assert.deepEqual(input, scope);
      return menu;
    },
    async () => {},
    undefined,
    store(),
  );
  assert.deepEqual(
    parsePublicationFrameChoices(await session.frameChoices(), session),
    menu.choices,
  );
  await session.verifyStoredFrame();
  assert.deepEqual(methods, ["objectTask.publicationFrameChoices"]);
  assert.equal(session.getSnapshot().draft.previewFrame, undefined);
  assert.match(render(session), /尚未核验/);
  assert.doesNotMatch(render(session), /data:image/);
  for (const field of [
    "projectId",
    "publicationRequestId",
    "versionId",
    "objectId",
  ] as const) {
    assert.throws(
      () =>
        parsePublicationFrameChoices({ ...menu, [field]: "foreign" }, session),
      /CHOICE_SCOPE_MISMATCH/,
    );
  }
  assert.throws(
    () =>
      parsePublicationFrameChoices(
        {
          ...menu,
          choices: [menu.choices[0], menu.choices[0]],
        },
        session,
      ),
    /CHOICE_SCOPE_MISMATCH/,
  );
  assert.throws(() =>
    parsePublicationFrameChoices(
      {
        ...menu,
        choices: [{ ...menu.choices[0], dataUrl: frame(a).frame.dataUrl }],
      },
      session,
    ),
  );
  assert.throws(() =>
    parsePublicationFrameChoices({ ...menu, status: "verified" }, session),
  );
});

test("an exact selected frame becomes bound only after verification and survives late selection races", async () => {
  const exact: PreviewFrameReference[] = [];
  const pendingB = deferred<unknown>();
  const pendingC = deferred<unknown>();
  const writes: unknown[] = [];
  const session = new ObjectPublicationFollowup(
    publication,
    async (method, input) => {
      if (method === "objectTask.createPublicationFollowup") {
        writes.push(input);
        throw Error("simulated response loss");
      }
      assert.equal(method, "objectTask.publicationFrames");
      const ref = (input as { previewFrame: PreviewFrameReference })
        .previewFrame;
      assert.deepEqual(input, { ...scope, previewFrame: ref });
      exact.push(ref);
      if (ref.runId === b.runId) return pendingB.promise;
      if (ref.runId === c.runId) return pendingC.promise;
      return [frame(ref)];
    },
    async () => {},
    () => "explicit-create",
    store(),
  );
  session.edit(completeDraft);
  await session.selectFrame(a);
  assert.deepEqual(session.getSnapshot().draft.previewFrame, a);
  assert.match(render(session), /data:image/);
  const bRequest = session.selectFrame(b);
  const cRequest = session.selectFrame(c);
  await session.create();
  assert.deepEqual(writes, []);
  assert.deepEqual(session.getSnapshot().draft.previewFrame, a);
  assert.equal(session.canCreateWithCurrentFrame(), false);
  pendingC.resolve([frame(c)]);
  await cRequest;
  pendingB.resolve([frame(b)]);
  await bRequest;
  assert.deepEqual(exact, [a, b, c]);
  assert.deepEqual(session.getSnapshot().draft.previewFrame, c);
  assert.equal(session.getSnapshot().verifiedFrame?.runId, c.runId);
  assert.equal(session.canCreateWithCurrentFrame(), true);
  await session.create();
  assert.deepEqual(writes, [
    {
      requestId: "explicit-create",
      ...scope,
      versionId: "v1",
      ...completeDraft,
      previewFrame: c,
    },
  ]);
});

test("refused or mismatched exact evidence never replaces the previous bound draft or silently submits without it", async () => {
  let writes = 0;
  const storage = store();
  const session = new ObjectPublicationFollowup(
    publication,
    async (method, input) => {
      if (method === "objectTask.createPublicationFollowup") {
        writes++;
        throw Error("must not create from a refusal");
      }
      assert.equal(method, "objectTask.publicationFrames");
      const ref = (input as { previewFrame: PreviewFrameReference })
        .previewFrame;
      if (ref.runId === b.runId) throw Error("PREVIEW_SAVED_NOT_FOUND");
      if (ref.runId === c.runId) return [frame(b)];
      return [frame(ref)];
    },
    async () => {},
    undefined,
    storage,
  );
  session.edit(completeDraft);
  await session.selectFrame(a);
  for (const ref of [b, c]) {
    await session.selectFrame(ref);
    assert.deepEqual(session.getSnapshot().draft.previewFrame, a);
    assert.deepEqual(session.getSnapshot().frameError?.reference, ref);
    assert.equal(session.getSnapshot().verifiedFrame?.id, a.frameId);
    assert.match(render(session), /未替换草稿中的编号帧/);
    assert.equal(session.canCreateWithCurrentFrame(), false);
    await session.create();
  }
  assert.equal(writes, 0);
  const restored = new ObjectPublicationFollowup(
    publication,
    async () => {
      assert.fail(
        "constructor must not indirectly read or change restored reference",
      );
    },
    async () => {},
    undefined,
    storage,
  );
  assert.deepEqual(restored.getSnapshot().draft.previewFrame, a);
  session.clearFrame();
  assert.equal(session.getSnapshot().draft.previewFrame, undefined);
  assert.equal(session.getSnapshot().verifiedFrame, undefined);
  assert.equal(session.canCreateWithCurrentFrame(), true);
});

test("older restored references use one exact read independent of the recent options and no background request can outlive an explicit clear", async () => {
  const storage = store();
  const seed = new ObjectPublicationFollowup(
    publication,
    async () => {
      assert.fail("staging sample restored draft must not call API");
    },
    async () => {},
    undefined,
    storage,
  );
  seed.edit({ ...completeDraft, previewFrame: old });
  const exact: unknown[] = [];
  const waiting = deferred<unknown>();
  const session = new ObjectPublicationFollowup(
    publication,
    async (method, input) => {
      if (method === "objectTask.publicationFrameChoices") return menu;
      assert.equal(method, "objectTask.publicationFrames");
      exact.push(input);
      if (exact.length > 1) return waiting.promise;
      return [frame(old)];
    },
    async () => {},
    undefined,
    storage,
  );
  assert.equal(session.canCreateWithCurrentFrame(), false);
  assert.deepEqual(
    parsePublicationFrameChoices(await session.frameChoices(), session),
    menu.choices,
  );
  await session.verifyStoredFrame();
  await session.verifyStoredFrame();
  assert.deepEqual(exact, [{ ...scope, previewFrame: old }]);
  assert.match(render(session), /已保留的编号帧（已核验）/);
  assert.match(render(session), /move this/);
  const started = session.selectFrame(b);
  session.clearFrame();
  waiting.resolve([frame(b)]);
  await started;
  assert.equal(session.getSnapshot().draft.previewFrame, undefined);
  assert.equal(session.getSnapshot().verifiedFrame, undefined);
  assert.doesNotMatch(render(session), /data:image/);
});
