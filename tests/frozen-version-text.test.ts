import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  findFrozenText,
  frozenTextPage,
  FrozenVersionText,
  SMALL_TEXT_LIMIT,
} from "../src/ui/object-preview/FrozenVersionText";

const pageUnits = 8 * 1024;

test("short verified text keeps a single complete pre without paging or search", () => {
  const content = "开始\n  <frozen> \r\nexact tail\n";
  const markup = renderToStaticMarkup(
    createElement(FrozenVersionText, { text: content }),
  );
  assert.match(markup, /<pre /);
  assert.match(markup, /&lt;frozen&gt;/);
  assert.match(markup, /exact tail/);
  assert.doesNotMatch(markup, /<button|<form/);
});

test("only the bounded first page is mounted for large verified text", () => {
  const markup = renderToStaticMarkup(
    createElement(FrozenVersionText, {
      text: "x".repeat(SMALL_TEXT_LIMIT) + "TAIL_ONLY",
    }),
  );
  assert.match(markup, /跳到页码/);
  assert.match(markup, /搜索全文/);
  assert.match(markup, /x{8192}<\/pre>/);
  assert.doesNotMatch(markup, /x{8193}|TAIL_ONLY/);
});

test("adjacent pages reconstruct literal Unicode, CRLF, whitespace and long lines", () => {
  for (const boundary of ["😀", "\r\n"]) {
    const text =
      "雪".repeat(pageUnits - 1) +
      boundary +
      "z".repeat(pageUnits) +
      "\n尾  \r\n";
    const pages = Array.from(
      { length: Math.ceil(text.length / pageUnits) },
      (_, p) => frozenTextPage(text, p),
    );
    assert.ok(pages[1]?.startsWith(boundary));
    assert.ok(pages.every((piece) => piece.length <= pageUnits + 128));
    assert.equal(pages.join(""), text);
  }
  const text =
    "z".repeat(pageUnits - 16) + "\nposition " + "w".repeat(pageUnits);
  assert.ok(frozenTextPage(text, 0).endsWith("\n"));
  assert.ok(frozenTextPage(text, 1).startsWith("position "));
  assert.equal(frozenTextPage(text, 0) + frozenTextPage(text, 1), text);
});

test("literal search advances and wraps both ways without normalization or requiring page membership", () => {
  const first = pageUnits - 4;
  const text =
    "n".repeat(first) + "MATCH-甲" + "y".repeat(pageUnits) + "MATCH-甲";
  const last = text.lastIndexOf("MATCH-甲");
  assert.equal(findFrozenText(text, "MATCH-甲", -1, "next"), first);
  assert.equal(findFrozenText(text, "MATCH-甲", first, "next"), last);
  assert.equal(findFrozenText(text, "MATCH-甲", last, "next"), first);
  assert.equal(findFrozenText(text, "MATCH-甲", first, "previous"), last);
  assert.equal(findFrozenText(text, "MATCH-甲", last, "previous"), first);
  assert.equal(findFrozenText(text, "match-甲", -1, "next"), -1);
  assert.equal(findFrozenText(text, "", -1, "previous"), -1);
  assert.equal(
    findFrozenText("x".repeat(300), "x".repeat(257), -1, "next"),
    -1,
  );
  assert.equal(findFrozenText("banana", "ana", 1, "next"), 3);
});
