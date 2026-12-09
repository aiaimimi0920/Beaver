import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OBJLoader } from "three/examples/jsm/loaders/OBJLoader.js";
import {
  modelPreviewDefaultNear,
  modelPreviewNearPlane,
  ModelPreviewPaint,
  modelPreviewPixelRatio,
  modelPreviewViewport,
} from "./model-preview-paint";

export function ModelPreview({
  url,
  fit = false,
}: {
  url: string;
  fit?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const [loadedModel, setLoadedModel] = useState(false);
  useEffect(() => {
    const host = ref.current!;
    let dead = false;
    let model: THREE.Object3D | undefined;
    setError("");
    setLoadedModel(false);
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true });
    } catch {
      setError("当前设备无法创建 WebGL 预览，可将模型交给 Codex 处理。");
      return;
    }
    host.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#090c11");
    scene.add(new THREE.HemisphereLight(0xffffff, 0x444455, 3));
    const light = new THREE.DirectionalLight(0xffffff, 3);
    light.position.set(3, 5, 4);
    scene.add(light);
    const camera = new THREE.PerspectiveCamera(
      45,
      1,
      modelPreviewDefaultNear,
      10000,
    );
    camera.position.set(3, 2, 3);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    let viewport: ReturnType<typeof modelPreviewViewport> = null;
    let hasSize = false;
    let contextLost = false;
    let resolution: MediaQueryList | undefined;
    let observedDpr: number | undefined;
    const resolutionChanged = () => resize();
    const syncPixelRatio = () => {
      const dpr = window.devicePixelRatio;
      if (observedDpr !== dpr) {
        resolution?.removeEventListener("change", resolutionChanged);
        resolution = window.matchMedia(`(resolution: ${dpr}dppx)`);
        resolution.addEventListener("change", resolutionChanged);
        observedDpr = dpr;
      }
      const ratio = modelPreviewPixelRatio(dpr);
      if (renderer.getPixelRatio() !== ratio) renderer.setPixelRatio(ratio);
    };
    const shown = () => !dead && !document.hidden && !host.closest("[hidden]");
    const paint = new ModelPreviewPaint(
      () => shown() && hasSize && !contextLost,
      () => {
        // Some environments expose a new ratio before delivering resize or
        // media-query notifications. Apply it on the next legitimate paint.
        syncPixelRatio();
        // With damping on, update emits "change" until the camera settles.
        controls.update();
        renderer.render(scene, camera);
      },
    );
    controls.addEventListener("change", paint.request);
    const resize = () => {
      const next =
        shown() &&
        modelPreviewViewport(host.clientWidth, host.clientHeight, fit);
      hasSize = !!next;
      if (!next || contextLost) {
        paint.cancel();
        return;
      }
      // Don't send a zero-size drawing buffer or aspect to a hidden preview.
      syncPixelRatio();
      if (viewport?.width !== next.width || viewport?.height !== next.height) {
        renderer.setSize(next.width, next.height);
        camera.aspect = next.width / next.height;
        camera.updateProjectionMatrix();
      }
      viewport = next;
      paint.request();
    };
    const loseContext = () => {
      contextLost = true;
      paint.cancel();
    };
    const restoreContext = () => {
      contextLost = false;
      viewport = null;
      resize();
    };
    renderer.domElement.addEventListener("webglcontextlost", loseContext);
    renderer.domElement.addEventListener(
      "webglcontextrestored",
      restoreContext,
    );
    document.addEventListener("visibilitychange", resize);
    window.addEventListener("resize", resize);
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(host);
    const loaded = (object: THREE.Object3D) => {
      if (dead) {
        dispose(object);
        return;
      }
      model = object;
      scene.add(object);
      const box = new THREE.Box3().setFromObject(object);
      const center = box.getCenter(new THREE.Vector3());
      const extent = box.getSize(new THREE.Vector3()).length() || 1;
      controls.target.copy(center);
      camera.position
        .copy(center)
        .add(new THREE.Vector3(extent, extent * 0.6, extent));
      camera.near = modelPreviewNearPlane(extent);
      camera.far = extent * 100 + 100;
      camera.updateProjectionMatrix();
      controls.update();
      paint.request();
      setLoadedModel(true);
    };
    const failed = (e: unknown) => {
      if (!dead) setError(String(e));
    };
    if (new URL(url).pathname.toLowerCase().endsWith(".obj"))
      new OBJLoader().load(url, loaded, undefined, failed);
    else new GLTFLoader().load(url, (g) => loaded(g.scene), undefined, failed);
    return () => {
      dead = true;
      observer.disconnect();
      document.removeEventListener("visibilitychange", resize);
      window.removeEventListener("resize", resize);
      resolution?.removeEventListener("change", resolutionChanged);
      renderer.domElement.removeEventListener("webglcontextlost", loseContext);
      renderer.domElement.removeEventListener(
        "webglcontextrestored",
        restoreContext,
      );
      paint.close();
      controls.removeEventListener("change", paint.request);
      controls.dispose();
      if (model) dispose(model);
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [url, fit]);
  return (
    <>
      <div
        className="model-view"
        style={fit ? { height: "100%", minHeight: 0 } : undefined}
        aria-label="3D 模型预览"
        data-loaded={loadedModel}
        ref={ref}
      />
      {error && <div className="error-box">模型预览失败：{error}</div>}
      {!fit && (
        <small className="muted">拖动旋转 · 滚轮缩放 · glTF / GLB / OBJ</small>
      )}
    </>
  );
}
function dispose(model: THREE.Object3D) {
  model.traverse((o) => {
    if (o instanceof THREE.Mesh) {
      o.geometry.dispose();
      for (const material of Array.isArray(o.material)
        ? o.material
        : [o.material]) {
        for (const value of Object.values(material))
          if (value instanceof THREE.Texture) value.dispose();
        material.dispose();
      }
    }
  });
}
