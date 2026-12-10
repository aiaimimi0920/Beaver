import assert from "node:assert/strict";
import test from "node:test";
import {
  ImageBitmapLoader,
  LoadingManager,
  Texture,
  TextureLoader,
} from "three";
import type { GLTFParser } from "three/examples/jsm/loaders/GLTFLoader.js";
import { modelPreviewEmbeddedTextures } from "../src/ui/model-preview-gltf";

function fixture(images: unknown[], textures: unknown[], bitmap = true) {
  const manager = new LoadingManager();
  const stock = bitmap
    ? (Object.create(ImageBitmapLoader.prototype) as ImageBitmapLoader)
    : new TextureLoader(manager);
  const image = Promise.resolve(new Texture());
  const calls: { index: number; source: number; loader: TextureLoader }[] = [];
  const parser = {
    json: { textures, images },
    options: { manager, crossOrigin: "anonymous" },
    textureLoader: stock,
    loadTextureImage(index: number, source: number, loader: TextureLoader) {
      calls.push({ index, source, loader });
      return image;
    },
  } as unknown as GLTFParser;
  return {
    manager,
    image,
    calls,
    load: modelPreviewEmbeddedTextures(parser).loadTexture!,
  };
}

test("PNG and JPEG keep Three's texture/cache path and use the same preview manager", () => {
  const f = fixture(
    [
      { bufferView: 4, mimeType: "image/png" },
      { bufferView: 5, mimeType: "image/jpeg" },
    ],
    [{ source: 1 }, { source: 0 }, { source: 0, sampler: 4 }],
  );
  for (let i = 0; i < 3; ++i) assert.equal(f.load(i), f.image);
  assert.deepEqual(
    f.calls.map(({ index, source }) => [index, source]),
    [
      [0, 1],
      [1, 0],
      [2, 0],
    ],
  );
  for (const { loader } of f.calls) {
    assert(loader instanceof TextureLoader);
    assert.equal(loader, f.calls[0]!.loader);
    assert.equal(loader.manager, f.manager);
    assert.equal(loader.crossOrigin, "anonymous");
  }
});

test("ordinary URIs, extensions, invalid shapes and an existing image decoder stay on the stock path", () => {
  const images = [
    { mimeType: "image/png", uri: "local.png" },
    {
      mimeType: "image/png",
      bufferView: 0,
      uri: "https://example.invalid/texture.png",
    },
    { mimeType: "image/png", bufferView: 0, uri: "data:image/png;base64,AA==" },
    { mimeType: "image/webp", bufferView: 0 },
    { mimeType: "image/png", bufferView: "0" },
    { mimeType: "image/jpeg", bufferView: -1 },
    { mimeType: "image/png", bufferView: 0, extensions: { EXT_other: {} } },
    { mimeType: "image/png", bufferView: 0 },
  ];
  const textures = [
    ...images.slice(0, -1).map((_, source) => ({ source })),
    { source: 7, extensions: { EXT_texture_webp: {} } },
    { source: "7" },
    { source: -1 },
    {},
  ];
  const f = fixture(images, textures);
  for (let i = 0; i <= textures.length; ++i) assert.equal(f.load(i), null);
  assert.equal(f.calls.length, 0);
  const fallback = fixture(images, [{ source: 7 }], false);
  assert.equal(fallback.load(0), null);
  assert.equal(fallback.calls.length, 0);
});

test("failed embedded decode releases its exact object URL and preserves the original error", (t) => {
  const f = fixture(
    [{ mimeType: "image/png", bufferView: 0 }],
    [{ source: 0 }],
  );
  f.load(0);
  const image = f.calls[0]!.loader;
  const good = "blob:fixture/good",
    bad = "blob:fixture/bad";
  const decodeError = new Error("invalid image");
  const result = new Texture();
  const underlying = t.mock.method(
    TextureLoader.prototype,
    "load",
    (
      url: string,
      onLoad?: (value: Texture) => void,
      _onProgress?: (event: ProgressEvent) => void,
      onError?: (error: unknown) => void,
    ) => {
      if (url === good) onLoad?.(result);
      else if (url === bad) onError?.(decodeError);
      else assert.fail("unexpected non-blob request");
      return result;
    },
  );
  const revoke = t.mock.method(URL, "revokeObjectURL", (_url: string) => {});
  const loaded: unknown[] = [],
    failures: unknown[] = [];
  assert.equal(
    image.load(good, (value) => loaded.push(value)),
    result,
  );
  assert.deepEqual(loaded, [result]);
  assert.equal(revoke.mock.callCount(), 0, "Three owns release on success");
  assert.equal(
    image.load(bad, undefined, undefined, (reason) => failures.push(reason)),
    result,
  );
  assert.equal(failures.length, 1);
  assert.equal(failures[0], decodeError);
  assert.deepEqual(revoke.mock.calls[0]?.arguments, [bad]);
  image.load("not-a-blob", undefined, undefined, (reason) =>
    failures.push(reason),
  );
  assert.equal(underlying.mock.callCount(), 2);
  assert.equal(revoke.mock.callCount(), 1);
  assert.match(String(failures[1]), /embedded glTF image/);
});
