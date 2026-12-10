import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OBJLoader } from "three/examples/jsm/loaders/OBJLoader.js";
import {
  modelPreviewAutoOffset,
  modelPreviewGltfBounds,
} from "./model-preview-framing";
import {
  modelPreviewDefaultNear,
  modelPreviewNearPlane,
  ModelPreviewPaint,
  modelPreviewPixelRatio,
  modelPreviewViewport,
} from "./model-preview-paint";

import { ModelPreviewAnimation } from "./model-preview-animation";
import { parseFrozenObjPreview } from "./model-preview-frozen-obj";
import { modelPreviewEmbeddedTextures } from "./model-preview-gltf";
import { applyObjDiffuse } from "./model-preview-obj";
import { disposeModelPreview } from "./model-preview-resource-disposal";

type Playback = {
  url: string;
  fit: boolean;
  driver: ModelPreviewAnimation;
  repaint: () => void;
};

type ObjPreview = {
  url: string;
  fit: boolean;
  model: THREE.Group;
  libraries: unknown;
  current: () => boolean;
  repaint: () => void;
};

type DefaultFrame = {
  center: THREE.Vector3;
  size: THREE.Vector3;
  extent: number;
};

type ModelPreviewProps = { fit?: boolean } & (
  | {
      url: string;
      readObjMtl?: (libraries: unknown) => Promise<string | undefined>;
      frozenObj?: never;
    }
  | { frozenObj: string; url?: never; readObjMtl?: never }
);

export function ModelPreview({
  url = "",
  frozenObj,
  fit = false,
  readObjMtl,
}: ModelPreviewProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const [loadedModel, setLoadedModel] = useState(false);
  const [playback, setPlayback] = useState<Playback>();
  const [objPreview, setObjPreview] = useState<ObjPreview>();
  useEffect(() => {
    const host = ref.current!;
    let dead = false;
    let model: THREE.Object3D | undefined;
    let animation: ModelPreviewAnimation | undefined;
    setPlayback(undefined);
    setObjPreview(undefined);
    setError("");
    setLoadedModel(false);
    let frozenModel: THREE.Group | undefined;
    if (frozenObj !== undefined) {
      try {
        frozenModel = parseFrozenObjPreview(frozenObj);
      } catch (error) {
        setError(String(error));
        return;
      }
    }
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true });
    } catch {
      if (frozenModel) disposeModelPreview(frozenModel);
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
    let initialFrame: DefaultFrame | undefined;
    let inputActive = false;
    let cameraAdjusted = false;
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
        const animating = animation?.frame(performance.now());
        renderer.render(scene, camera);
        if (animating) paint.request();
      },
    );
    const inputStarted = () => {
      inputActive = true;
    };
    const inputEnded = () => {
      inputActive = false;
    };
    const viewChanged = () => {
      if (inputActive && initialFrame) cameraAdjusted = true;
      paint.request();
    };
    controls.addEventListener("start", inputStarted);
    controls.addEventListener("end", inputEnded);
    controls.addEventListener("change", viewChanged);
    const frameDefaultView = ({ center, size, extent }: DefaultFrame) => {
      camera.position
        .copy(center)
        .add(
          modelPreviewAutoOffset(
            size,
            extent,
            camera.aspect,
            camera.fov,
            camera.up,
          ),
        );
    };
    const resize = () => {
      const next =
        shown() &&
        modelPreviewViewport(host.clientWidth, host.clientHeight, fit);
      hasSize = !!next;
      if (!next || contextLost) {
        animation?.resetClock();
        paint.cancel();
        return;
      }
      // Don't send a zero-size drawing buffer or aspect to a hidden preview.
      syncPixelRatio();
      if (viewport?.width !== next.width || viewport?.height !== next.height) {
        renderer.setSize(next.width, next.height);
        camera.aspect = next.width / next.height;
        if (initialFrame && !inputActive && !cameraAdjusted)
          frameDefaultView(initialFrame);
        camera.updateProjectionMatrix();
      }
      viewport = next;
      paint.request();
    };
    const loseContext = () => {
      contextLost = true;
      animation?.resetClock();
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
    const loaded = (
      object: THREE.Object3D,
      clips: THREE.AnimationClip[] = [],
      gltfMaterials?: unknown,
    ) => {
      if (dead) {
        disposeModelPreview(object);
        return;
      }
      model = object;
      scene.add(object);
      const box = modelPreviewGltfBounds(object, gltfMaterials);
      const center = box.getCenter(new THREE.Vector3());
      const size = box.getSize(new THREE.Vector3());
      const extent = size.length() || 1;
      controls.target.copy(center);
      const frame = { center, size, extent };
      frameDefaultView(frame);
      camera.near = modelPreviewNearPlane(extent);
      camera.far = extent * 100 + 100;
      camera.updateProjectionMatrix();
      controls.update();
      initialFrame = frame;
      paint.request();
      setLoadedModel(true);
      if (clips.length) {
        animation = new ModelPreviewAnimation(object, clips);
        if (animation.clips.length)
          setPlayback({ url, fit, driver: animation, repaint: paint.request });
      }
    };
    const failed = (e: unknown) => {
      if (!dead) setError(String(e));
    };
    if (frozenModel) {
      loaded(frozenModel);
    } else if (new URL(url).pathname.toLowerCase().endsWith(".obj")) {
      new OBJLoader().load(
        url,
        (group) => {
          loaded(group);
          if (!dead && "materialLibraries" in group) {
            setObjPreview({
              url,
              fit,
              model: group,
              libraries: group.materialLibraries,
              current: () => !dead && model === group,
              repaint: paint.request,
            });
          }
        },
        undefined,
        failed,
      );
    } else {
      const loader = new GLTFLoader();
      if ("__TAURI__" in window) loader.register(modelPreviewEmbeddedTextures);
      loader.load(
        url,
        (g) =>
          loaded(
            g.scene,
            g.animations,
            g.animations.length ? undefined : g.parser.json.materials,
          ),
        undefined,
        failed,
      );
    }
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
      controls.removeEventListener("start", inputStarted);
      controls.removeEventListener("end", inputEnded);
      controls.removeEventListener("change", viewChanged);
      controls.dispose();
      animation?.close();
      if (model) disposeModelPreview(model);
      renderer.dispose();
      // A retired canvas must not compete with still-active preview contexts.
      const context = renderer.getContext();
      if (!context.isContextLost())
        context.getExtension("WEBGL_lose_context")?.loseContext();
      renderer.domElement.remove();
    };
  }, [url, fit, frozenObj]);

  useEffect(() => {
    if (
      !objPreview ||
      objPreview.url !== url ||
      objPreview.fit !== fit ||
      !readObjMtl
    )
      return;
    let live = true;
    let restore: (() => void) | undefined;
    void readObjMtl(objPreview.libraries)
      .then((text) => {
        if (!live || !objPreview.current() || typeof text !== "string") return;
        restore = applyObjDiffuse(objPreview.model, text);
        if (restore) objPreview.repaint();
      })
      .catch(() => {
        // Material is optional; rejection never hides the loaded geometry.
      });
    return () => {
      live = false;
      if (restore && objPreview.current()) {
        restore();
        objPreview.repaint();
      }
    };
  }, [url, fit, objPreview, readObjMtl]);
  return (
    <>
      <div
        style={{
          position: "relative",
          ...(fit ? { height: "100%", minHeight: 0 } : {}),
        }}
      >
        <div
          className="model-view"
          style={fit ? { height: "100%", minHeight: 0 } : undefined}
          aria-label="3D 模型预览"
          data-loaded={loadedModel}
          ref={ref}
        />
        {playback?.url === url && playback.fit === fit && (
          <ClipControls key={url + fit} playback={playback} />
        )}
      </div>
      {error && (
        <div
          className="error-box"
          role={frozenObj === undefined ? undefined : "alert"}
        >
          模型预览失败：{error}
        </div>
      )}
      {!fit && (
        <small className="muted">
          拖动旋转 · 滚轮缩放 ·{" "}
          {frozenObj === undefined ? "glTF / GLB / OBJ" : "冻结 OBJ"}
        </small>
      )}
    </>
  );
}
function ClipControls({ playback }: { playback: Playback }) {
  const [active, setActive] = useState(false);
  const [index, setIndex] = useState(0);
  const [seconds, setSeconds] = useState("0");
  const [inspecting, setInspecting] = useState<number>();
  const duration = playback.driver.clips[index]!.duration;
  const target = Number(seconds);
  const valid =
    seconds.trim() !== "" &&
    Number.isFinite(target) &&
    target >= 0 &&
    target <= duration;
  const seek = (value: number) => {
    if (!playback.driver.seek(value)) return;
    setActive(false);
    setInspecting(value);
    setSeconds(String(value));
    playback.repaint();
  };
  return (
    <div
      role="group"
      aria-label="动画预览"
      style={{
        position: "absolute",
        left: 8,
        top: 8,
        display: "flex",
        alignItems: "center",
        flexWrap: "wrap",
        gap: 8,
        maxWidth: "calc(100% - 16px)",
      }}
    >
      <select
        aria-label="模型动画"
        style={{ minWidth: 0, maxWidth: "100%" }}
        value={index}
        onChange={(event) => {
          const next = Number(event.target.value);
          if (!playback.driver.clips[next]) return;
          playback.driver.select(next);
          setIndex(next);
          setActive(false);
          setSeconds("0");
          setInspecting(undefined);
          playback.repaint();
        }}
      >
        {playback.driver.clips.map((clip, i) => (
          <option key={i} value={i}>
            {clip.name || "动画 " + (i + 1)}
          </option>
        ))}
      </select>
      <button
        type="button"
        style={{ flexShrink: 0 }}
        onClick={() => {
          setActive(playback.driver.toggle());
          setInspecting(playback.driver.elapsed);
          playback.repaint();
        }}
      >
        {active ? "暂停动画" : "播放动画"}
      </button>
      <label style={{ display: "flex", alignItems: "center", gap: 4 }}>
        动画定位（秒）
        <input
          type="number"
          aria-label="动画定位时间（秒）"
          min={0}
          max={duration}
          step="any"
          inputMode="decimal"
          style={{ width: "5rem" }}
          value={seconds}
          onChange={(event) => setSeconds(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter") return;
            event.preventDefault();
            if (valid) seek(target);
          }}
        />
      </label>
      <button type="button" disabled={!valid} onClick={() => seek(target)}>
        定位并暂停
      </button>
      <button type="button" onClick={() => seek(duration)}>
        查看末帧
      </button>
      <small>
        {!active && inspecting !== undefined
          ? `当前 ${displaySeconds(inspecting)} 秒 · `
          : ""}
        时长 {displaySeconds(duration)} 秒
      </small>
    </div>
  );
}

function displaySeconds(seconds: number) {
  return Number(seconds.toPrecision(7)).toString();
}
