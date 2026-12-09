import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  publicationDecisionSchema,
  publicationNoteBudget,
  publicationNoteByteLimit,
  publicationRequestSchema,
} from "../src/shared/object-publication";
import { PublicationNoteField } from "../src/ui/object-tasks/PublicationNoteField";

const mixed = "调".repeat(1332) + "🙂";
const overBudget = "校".repeat(1334);

test("field and request semantics agree on the full original UTF-8 bytes of acceptance and disposition", () => {
  assert.equal(publicationNoteByteLimit, 4_000);
  for (const [text, bytes, valid] of [
    ["", 0, false],
    [" \t ", 3, false],
    [mixed, 4_000, true],
    ["好".repeat(1333) + " ", 4_000, true],
    [mixed + " ", 4_001, false],
    [overBudget, 4_002, false],
  ] as const) {
    assert.deepEqual(publicationNoteBudget(text), {
      bytes,
      valid,
      over: bytes > publicationNoteByteLimit,
    });
    for (const schema of [
      publicationRequestSchema.shape.acceptanceNote,
      publicationDecisionSchema.shape.note,
    ]) {
      const parsed = schema.safeParse(text);
      assert.equal(parsed.success, valid);
      if (parsed.success) assert.equal(parsed.data, text);
    }
  }
});

function render(value: string) {
  return renderToStaticMarkup(
    createElement(PublicationNoteField, {
      label: "处置说明",
      value,
      budget: publicationNoteBudget(value),
      change: () => {},
    }),
  );
}

test("exact-boundary and invalid notes render actionable, correctly described controls without clipping text", () => {
  const valid = render(mixed);
  assert.match(valid, /4000 \/ 4000 UTF-8 字节/);
  assert.doesNotMatch(valid, /aria-invalid/);
  const invalid = render(overBudget);
  assert.match(invalid, /aria-invalid="true"/);
  assert.match(invalid, /4002 \/ 4000 UTF-8 字节.*超出上限/);
  assert.ok(invalid.includes(overBudget));
  assert.doesNotMatch(invalid, /maxlength/i);
  const descriptionId = invalid.match(/aria-describedby="([^"]+)"/)?.[1];
  const labelId = invalid.match(/aria-labelledby="([^"]+)"/)?.[1];
  assert.ok(descriptionId && labelId);
  assert.ok(invalid.includes(`<small id="${descriptionId}">`));
  assert.ok(invalid.includes(`<span id="${labelId}">处置说明</span>`));
  assert.match(render(" \t "), /不能只有空白/);
  assert.doesNotMatch(render(""), /aria-invalid/);
});
