import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { PublicationPreview } from "../src/shared/object-publication";
import { ObjectPublicationFeedback } from "../src/ui/object-tasks/ObjectPublicationFeedback";
import { ObjectPublication } from "../src/ui/object-tasks/object-publication";
import {
  finalRelocationFixture,
  finalRelocationPngFixture,
  publicationStorage,
} from "./fixtures/final-relocation";
import { relocation } from "./fixtures/feedback-relocation";

type Feedback = PublicationPreview["feedback"][number];
const props = (preview: PublicationPreview, feedback: Feedback) => ({
  feedback,
  session: new ObjectPublication(
    preview.review,
    async () => {
      throw new Error("Rendering disclosure must not perform a read");
    },
    async () => {
      throw new Error("Rendering disclosure must not mutate");
    },
    undefined,
    publicationStorage(),
  ),
});
const onLoaded = () => {};
const onImageLoaded = () => {};

test("current required archival source starts visible without mounting optional historical evidence", () => {
  for (const alreadyPublished of [false, true]) {
    const f = finalRelocationFixture(alreadyPublished);
    f.feedback.relocation = {
      ...relocation,
      sourceAttemptId: "earlier-attempt",
      sourceFrame: { runId: "earlier-run", frameId: "earlier-frame" },
    };
    const markup = renderToStaticMarkup(
      createElement(ObjectPublicationFeedback, {
        ...props(f.preview, f.feedback),
        onLoaded,
        onImageLoaded,
      }),
    );
    assert.match(markup, /aria-expanded="true"[^>]*>收起原始存档/);
    assert.match(markup, /aria-expanded="false"[^>]*>回看历史映射来源帧/);
    assert.match(markup, /earlier-run \/ earlier-frame/);
    assert.doesNotMatch(markup, /<legend>历史来源编号帧<\/legend>/);
    assert.match(
      markup,
      alreadyPublished ? /原发布版本编号帧/ : /候选输出的编号存档帧/,
    );
  }
});

test("required frozen PNG starts visible; an unrelated callback does not force its disclosure", () => {
  const f = finalRelocationPngFixture();
  const base = props(f.preview, f.feedback);
  const required = renderToStaticMarkup(
    createElement(ObjectPublicationFeedback, { ...base, onImageLoaded }),
  );
  assert.match(required, /aria-expanded="true"[^>]*>收起原始图片/);
  assert.match(required, /重新读取原始冻结图片/);
  const notRequired = renderToStaticMarkup(
    createElement(ObjectPublicationFeedback, { ...base, onLoaded }),
  );
  assert.match(notRequired, /aria-expanded="false"[^>]*>回看原始图片与编号/);
  assert.doesNotMatch(notRequired, /重新读取原始冻结图片/);
});

test("ordinary history stays collapsed until the reviewer opts to inspect it", () => {
  const f = finalRelocationFixture();
  f.feedback.relocation = relocation;
  const markup = renderToStaticMarkup(
    createElement(ObjectPublicationFeedback, props(f.preview, f.feedback)),
  );
  assert.match(markup, /aria-expanded="false"[^>]*>回看原始存档与编号/);
  assert.doesNotMatch(markup, /回看历史映射来源帧|候选输出的编号存档帧/);
  assert.match(markup, /已确认的历史区域对应/);
});
