import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  FlowNumberField,
  focusInvalidFlowNumber,
  validFlowNumber,
} from "../src/ui/validation/FlowNumberField";

const numeric = (value: string, valueAsNumber: number, valid = true) => ({
  value,
  valueAsNumber,
  validity: { valid },
});

test("empty and partial numbers are distinct from every valid native numeric value", () => {
  assert.equal(validFlowNumber(numeric("", 0)), null);
  assert.equal(validFlowNumber(numeric("", Number.NaN, false)), null);
  assert.equal(validFlowNumber(numeric("-", Number.NaN, false)), null);
  assert.equal(validFlowNumber(numeric("1e", Number.NaN, false)), null);
  assert.equal(validFlowNumber(numeric("0", 0)), 0);
  assert.equal(validFlowNumber(numeric("0.963", 0.963)), 0.963);
  assert.equal(validFlowNumber(numeric("-2", -2)), -2);
  assert.equal(validFlowNumber(numeric("1e3", 1000)), 1000);
});

test("browser range, step and bad-input guards remain binding and no nonfinite value can pass", () => {
  assert.equal(validFlowNumber(numeric("-1", -1, false)), null);
  assert.equal(validFlowNumber(numeric("4294967296", 4294967296, false)), null);
  assert.equal(validFlowNumber(numeric("0.9632", 0.9632, false)), null);
  assert.equal(validFlowNumber(numeric("1e309", Infinity)), null);
  assert.equal(validFlowNumber(numeric("NaN", Number.NaN)), null);
});

test("guard reports only a pending local field, not every invalid control in the form", () => {
  const queried: string[] = [];
  const events: string[] = [];
  let invalid = false;
  const form = {
    querySelector: (selector: string) => {
      queried.push(selector);
      return invalid
        ? {
            focus: () => events.push("focus"),
            reportValidity: () => events.push("report"),
          }
        : null;
    },
  } as unknown as HTMLFormElement;
  assert.equal(focusInvalidFlowNumber(null), false);
  assert.equal(focusInvalidFlowNumber(form), false);
  assert.deepEqual(events, []);
  invalid = true;
  assert.equal(focusInvalidFlowNumber(form), true);
  assert.deepEqual(queried, [
    "input[data-flow-number-draft-invalid]",
    "input[data-flow-number-draft-invalid]",
  ]);
  assert.deepEqual(events, ["focus", "report"]);
});

test("existing zero and legacy fractional inputs retain their native display and constraints on mount", () => {
  const initialHtml = (value: number) =>
    renderToStaticMarkup(
      createElement(FlowNumberField, {
        value,
        min: 0,
        max: 4294967295,
        step: 0.001,
        change() {},
      }),
    );
  assert.match(initialHtml(0), /value="0"/);
  assert.match(initialHtml(0.9632), /value="0.9632"/);
  const html = initialHtml(0.9632);
  assert.match(html, /type="number"/);
  assert.match(html, /min="0" max="4294967295" step="0.001"/);
  assert.match(html, /required=""/);
  assert.doesNotMatch(html, /data-flow-number-draft-invalid/);
});
