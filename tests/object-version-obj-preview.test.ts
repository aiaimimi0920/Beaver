import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  FROZEN_OBJ_PREVIEW_BYTES,
  parseFrozenObjPreview,
} from "../src/ui/model-preview-frozen-obj";
import { VersionFileView } from "../src/ui/object-preview/ObjectVersionFilePreview";
import { ObjectVersionFile } from "../src/ui/object-preview/object-version-file";
import { disposeModelPreview } from "../src/ui/model-preview-resource-disposal";
import { Mesh } from "three";

const vertices = "v 0 0 0\nv 1 0 0\nv 0 2 0\n";
const face = "f 1 2 3\n";
const authored = `mtllib https://invalid.example/not-requested.mtl\n# 冻结 & 原文 <a>\n${vertices}${face}`;

async function versionMarkup(path: string, source: string) {
  const request = {
    projectId: "exact-project",
    objectId: "exact-object",
    versionId: "exact-version",
    path,
    sha256: createHash("sha256").update(source).digest("hex"),
  };
  const calls: unknown[] = [];
  const session = new ObjectVersionFile(async (method, input) => {
    calls.push([method, input]);
    return {
      request,
      byteCount: Buffer.byteLength(source, "utf8"),
      content: { kind: "text", text: source },
    };
  });
  await session.open(request);
  const html = renderToStaticMarkup(
    createElement(VersionFileView, { session, expected: request }),
  );
  assert.deepEqual(calls, [["object.versionFile", request]]);
  assert.match(html, new RegExp(request.sha256));
  return html;
}

test("frozen OBJ opens first as exact text, with an opt-in only in-scope mesh", async () => {
  const html = await versionMarkup("models/Authored.OBJ", authored);
  assert.match(html, /aria-expanded="false"[^>]*>查看冻结 OBJ 网格/);
  assert.match(html, /mtllib https:\/\/invalid\.example\/not-requested\.mtl/);
  assert.match(html, /冻结 &amp; 原文 &lt;a&gt;/);
  assert.match(html, /f 1 2 3\n<\/pre>/);
  assert.doesNotMatch(html, /<canvas|<a\b|model-view/);

  const disguised = await versionMarkup("models/Authored.obj.txt", authored);
  assert.match(disguised, /仅显示文本/);
  assert.doesNotMatch(disguised, /查看冻结 OBJ 网格/);
  const capped = await versionMarkup(
    "models/Large.obj",
    `${authored}#${"龟".repeat(Math.ceil(FROZEN_OBJ_PREVIEW_BYTES / 3))}`,
  );
  assert.match(capped, /超过 500 KiB 网格预览上限，仍可查看原文/);
  assert.match(capped, /冻结 &amp; 原文 &lt;a&gt;/);
  assert.doesNotMatch(capped, /查看冻结 OBJ 网格|model-view/);
});

test("frozen mesh preserves authored vertices and never loads a referenced library", () => {
  const parsed = parseFrozenObjPreview(authored);
  assert.equal(parsed.children.length, 1);
  const mesh = parsed.children[0];
  assert.ok(mesh instanceof Mesh);
  assert.deepEqual(
    Array.from(mesh.geometry.getAttribute("position").array),
    [0, 0, 0, 1, 0, 0, 0, 2, 0],
  );
  assert.ok(
    !Array.isArray(mesh.material) &&
      !("map" in mesh.material && mesh.material.map),
  );
  disposeModelPreview(parsed);
});

test("frozen mesh budgets apply to actual UTF-8, total expanded triangles, and draws", () => {
  const atLimit = parseFrozenObjPreview(vertices + face.repeat(50_000));
  assert.equal(
    (atLimit.children[0] as Mesh).geometry.getAttribute("position").count,
    150_000,
  );
  disposeModelPreview(atLimit);
  assert.throws(
    () =>
      parseFrozenObjPreview(vertices + face.repeat(50_000) + "o next\n" + face),
    /50,000 个三角形/,
  );
  assert.throws(
    () =>
      parseFrozenObjPreview(
        vertices +
          Array.from({ length: 513 }, (_, i) => `o mesh${i}\n${face}`).join(""),
      ),
    /512 个绘制分组/,
  );
  const source = vertices + face + "#" + "龟".repeat(180_000);
  assert.ok(source.length < FROZEN_OBJ_PREVIEW_BYTES);
  assert.ok(Buffer.byteLength(source, "utf8") > FROZEN_OBJ_PREVIEW_BYTES);
  assert.throws(() => parseFrozenObjPreview(source), /500 KiB/);
});

test("invalid, non-triangle or degenerate-only frozen meshes do not claim a render", () => {
  for (const source of [
    "v 0 0 0\n",
    vertices + "l 1 2\n",
    "v 0 0 0\nv 1 1 1\nv 2 2 2\n" + face,
    vertices.replace("v 1", "v Infinity") + face,
    vertices + "vt Infinity 0\nf 1/1 2/1 3/1\n",
    vertices + "vn NaN 0 0\nf 1//1 2//1 3//1\n",
  ]) {
    assert.throws(() => parseFrozenObjPreview(source), /有效三角网格/);
  }
  const mixed = parseFrozenObjPreview(vertices + "f 1 1 1\n" + face);
  assert.ok(mixed.children[0] instanceof Mesh);
  disposeModelPreview(mixed);
});
