import assert from "node:assert/strict";
import test from "node:test";
import {
  editorDisplayText,
  editorPageAt,
  editorPages,
  replaceEditorPage,
  selectionFocus,
  selectionFromDisplay,
  sourceTextAfterInput,
  selectionInPage,
  type EditorSelection,
} from "../src/ui/paged-editor-offsets";

const caret = (position: number): EditorSelection => ({
  start: position,
  end: position,
  direction: "none",
});

test("logical pages differ from character counts without breaking CJK, newlines or surrogate pairs", () => {
  const value = "头\n起🧪\n末\n\n";
  const pages = editorPages(value, 2);
  assert.deepEqual(pages, [
    { start: 0, end: 6, text: "头\n起🧪\n" },
    { start: 6, end: 9, text: "末\n\n" },
  ]);
  assert.equal(pages.map((page) => page.text).join(""), value);
  assert.equal(editorPageAt(pages, 6), 1);
  assert.equal(editorPageAt(pages, 9), 1);
  assert.equal(editorPageAt(editorPages("", 2), 0), 0);
  assert(pages.every((page) => !/\p{Surrogate}/u.test(page.text)));
});

test("typing and pasted multi-page text append in exact order at soft or hard page boundaries", () => {
  for (const prefix of ["abcdefgh", "第一行\n第二行\n", "AAAAAAA🧪"]) {
    let text = prefix;
    let offset = prefix.length;
    const tail = ["A", "B", "Ｃ", "🛠️", "D", "\n新行", "\n", "下一页"];
    for (const addition of tail) {
      const pages = editorPages(text, 4);
      const page = pages[editorPageAt(pages, offset)]!;
      const local = selectionInPage(page, caret(offset)).start;
      const replacement =
        page.text.slice(0, local) + addition + page.text.slice(local);
      text = replaceEditorPage(text, page, replacement);
      offset += addition.length;
    }
    assert.equal(text, prefix + tail.join(""));
    assert.ok(!/\p{Surrogate}/u.test(text));
  }
});

test("resize keeps a backwards range at the same source offset when it still fits", () => {
  const source = "0123456789abcdefghijklmnopqrstuvwxyz";
  const selection: EditorSelection = {
    start: 19,
    end: 23,
    direction: "backward",
  };
  const old = editorPages(source, 4);
  const wider = editorPages(source, 6);
  const oldPage = old[editorPageAt(old, selectionFocus(selection))]!;
  const newPage = wider[editorPageAt(wider, selectionFocus(selection))]!;
  assert.notEqual(oldPage.start, newPage.start);
  const translated = selectionInPage(newPage, selection);
  assert.deepEqual(translated, { start: 7, end: 11, direction: "backward" });
  assert.equal(
    newPage.text.slice(translated.start, translated.end),
    source.slice(19, 23),
  );
  assert.equal(
    replaceEditorPage(
      source,
      newPage,
      newPage.text.slice(0, translated.start) +
        "X" +
        newPage.text.slice(translated.end),
    ),
    source.slice(0, 19) + "X" + source.slice(23),
  );
});

test("range crossing after resize safely collapses to its focus; replacement deletes no unseen text", () => {
  const value = "0123456789abcdefghijklmnopqrstuvwxyz";
  for (const direction of ["forward", "backward"] as const) {
    const selection = { start: 19, end: 27, direction };
    const narrowed = editorPages(value, 3);
    const active = selectionFocus(selection);
    const page = narrowed[editorPageAt(narrowed, active)]!;
    const selected = selectionInPage(page, selection);
    assert.equal(selected.start, selected.end);
    assert.equal(page.start + selected.start, active);
    assert.equal(
      replaceEditorPage(
        value,
        page,
        page.text.slice(0, selected.start) +
          "!" +
          page.text.slice(selected.end),
      ),
      value.slice(0, active) + "!" + value.slice(active),
    );
  }
});

test("restoring a clipped or half-surrogate DOM range never splits an astral character", () => {
  const page = { start: 100, end: 104, text: "a🧪b" };
  assert.deepEqual(selectionInPage(page, caret(102)), caret(3));
  assert.deepEqual(
    selectionInPage(page, { start: 102, end: 102, direction: "backward" }),
    caret(1),
  );
  const ranged = selectionInPage(page, {
    start: 102,
    end: 103,
    direction: "forward",
  });
  assert.deepEqual(ranged, { start: 1, end: 3, direction: "forward" });
  assert.equal(page.text.slice(ranged.start, ranged.end), "🧪");
  assert.deepEqual(
    selectionInPage(page, { start: 98, end: 102, direction: "forward" }),
    caret(3),
  );
});

test("editing a CRLF draft preserves untouched Windows line endings and maps DOM offsets", () => {
  const value = "Line A\r\nLine B\r\n";
  const page = editorPages(value, 24)[0]!;
  assert.equal(editorDisplayText(page.text), "Line A\nLine B\n");
  assert.equal(sourceTextAfterInput(page, editorDisplayText(page.text)), value);
  const selected = selectionFromDisplay(page, {
    start: 7,
    end: 11,
    direction: "backward",
  });
  assert.deepEqual(selected, { start: 8, end: 12, direction: "backward" });
  assert.deepEqual(selectionInPage(page, selected), {
    start: 7,
    end: 11,
    direction: "backward",
  });
  assert.equal(
    sourceTextAfterInput(page, "Line A\nLine B!\n"),
    "Line A\r\nLine B!\r\n",
  );
});
