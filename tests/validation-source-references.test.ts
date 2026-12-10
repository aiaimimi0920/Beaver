import assert from "node:assert/strict";
import test from "node:test";
import type { SourceReference } from "../src/ui/validation/flow";
import { validationSourceReferences } from "../src/ui/validation/validation-source-references";

const ref = (path: string): SourceReference => ({
  path,
  node: "Scene/Actor",
  symbol: "inspect",
  source: "author",
});

test("preserve the first saved JSON reference, order and different provenance on the same path", () => {
  const author = ref("res://actor.gd");
  const runtime: SourceReference = { ...author, source: "runtime" };
  const differentNode: SourceReference = { ...author, node: "Scene/Camera" };
  const differentSymbol: SourceReference = { ...author, symbol: "update" };
  const relative: SourceReference = { ...author, path: "actor.gd" };
  const legacyOrder: SourceReference = {
    source: author.source,
    symbol: author.symbol,
    node: author.node,
    path: author.path,
  };
  const other = ref("res://stage.gd");
  const output = validationSourceReferences(
    [author, other, { ...author }],
    [
      { ...other },
      runtime,
      differentNode,
      differentSymbol,
      relative,
      legacyOrder,
    ],
  );
  const expected = [
    author,
    other,
    runtime,
    differentNode,
    differentSymbol,
    relative,
    legacyOrder,
  ];
  assert.equal(output.length, expected.length);
  expected.forEach((value, i) => assert.strictEqual(output[i], value));
});

test("read each reference identity once even if a flow and capture share many entries", () => {
  let reads = 0;
  const flow = Array.from({ length: 124 }, (_, i): SourceReference => ({
    ...ref("res://scene-" + i + ".gd"),
    get node() {
      reads++;
      return "Scene/Actor";
    },
  }));
  const capture = [...flow].reverse();
  const output = validationSourceReferences(flow, capture);
  assert.equal(reads, 248);
  assert.equal(output.length, 124);
  output.forEach((value, i) => assert.strictEqual(value, flow[i]));
  assert.deepEqual(validationSourceReferences(undefined, undefined), []);
});
