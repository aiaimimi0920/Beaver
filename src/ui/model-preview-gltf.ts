import { ImageBitmapLoader, Texture, TextureLoader } from "three";
import type {
  GLTFLoaderPlugin,
  GLTFParser,
} from "three/examples/jsm/loaders/GLTFLoader.js";

class EmbeddedPreviewTextureLoader extends TextureLoader {
  override load(
    url: string,
    onLoad?: (data: Texture) => void,
    onProgress?: (event: ProgressEvent) => void,
    onError?: (error: unknown) => void,
  ): Texture {
    if (!url.startsWith("blob:")) {
      onError?.(new Error("Expected an embedded glTF image"));
      return new Texture();
    }
    return super.load(url, onLoad, onProgress, (error) => {
      // Three revokes on success, but not when image decoding fails.
      URL.revokeObjectURL(url);
      onError?.(error);
    });
  }
}

export function modelPreviewEmbeddedTextures(
  parser: GLTFParser,
): GLTFLoaderPlugin {
  let images: EmbeddedPreviewTextureLoader | undefined;
  return {
    name: "BeaverPreviewEmbeddedImage",
    loadTexture(index) {
      if (!(parser.textureLoader instanceof ImageBitmapLoader)) return null;
      const texture = parser.json.textures?.[index];
      const source = texture?.source;
      if (
        texture?.extensions !== undefined ||
        !Number.isSafeInteger(source) ||
        source < 0
      )
        return null;

      const image = parser.json.images?.[source];
      if (
        !image ||
        image.uri !== undefined ||
        image.extensions !== undefined ||
        !Number.isSafeInteger(image.bufferView) ||
        image.bufferView < 0 ||
        (image.mimeType !== "image/png" && image.mimeType !== "image/jpeg")
      )
        return null;

      // Three makes an object URL from this buffer view. The desktop renderer
      // permits it as an image, not as a fetch. Keep the stock texture setup.
      images ??= new EmbeddedPreviewTextureLoader(
        parser.options.manager,
      ).setCrossOrigin(parser.options.crossOrigin);
      return parser.loadTextureImage(index, source, images);
    },
  };
}
