import { useLayoutEffect, useRef, useState } from "react";
import { errorMessage } from "../notification-state";
import {
  RainSession,
  type Progress,
  type RainBridge,
  type Trace,
} from "./after-rain";

type Monitor = "A" | "B";
const quiet: Progress = { seconds: 0, count: 0, level: 0 };

function time(seconds: number) {
  return [Math.floor(seconds / 60), Math.floor(seconds % 60)]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}

export function AfterRain({ bridge }: { bridge: RainBridge }) {
  const [linked] = useState<Monitor>(() => (Math.random() < 0.5 ? "A" : "B"));
  const [monitor, setMonitor] = useState<Monitor>("A");
  const [mode, setMode] = useState<"live" | "replay" | "idle">("idle");
  const [trace, setTrace] = useState<Trace>();
  const [progress, setProgress] = useState(quiet);
  const [error, setError] = useState("");
  const [choice, setChoice] = useState("");
  const stream = useRef<RainSession | null>(null);
  const active = mode !== "idle";

  useLayoutEffect(() => {
    const hide = () => {
      if (document.hidden) void stream.current?.stop();
    };
    document.addEventListener("visibilitychange", hide);
    return () => {
      document.removeEventListener("visibilitychange", hide);
      void stream.current?.stop();
      stream.current = null;
    };
  }, []);

  function listen(which: Monitor) {
    if (stream.current) stream.current.coupled = which === linked;
    setMonitor(which);
  }

  function start(which: Monitor, replay?: Trace) {
    if (stream.current || document.hidden) return;
    setError("");
    setProgress(quiet);
    setMonitor(which);
    try {
      const current = new RainSession(
        new AudioContext(),
        bridge,
        which === linked,
        replay,
        (v) => {
          if (stream.current === current) setProgress(v);
        },
        (record, reason) => {
          if (stream.current !== current) return;
          stream.current = null;
          setMode("idle");
          if (record) setTrace(record);
          if (reason) setError(errorMessage(reason));
        },
      );
      stream.current = current;
      setMode(replay ? "replay" : "live");
      void current.start();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  const live = mode === "live" && progress.seconds > 0;
  return (
    <section className="after-rain" aria-label="无谱试听">
      <div className="rain-cover">
        <svg viewBox="0 0 300 160" aria-hidden="true">
          {[0, 1, 2, 3, 4, 5, 6].map((i) => (
            <ellipse
              key={i}
              cx="150"
              cy="85"
              rx={
                22 + i * 18 + (active ? Math.min(progress.level * 230, 25) : 0)
              }
              ry={7 + i * 7}
              opacity={0.84 - i * 0.1}
            />
          ))}
          <circle cx="150" cy="57" r="4" />
        </svg>
        <span>无谱生成 · 本地实时合成</span>
        <h1>雨停以后</h1>
        <p>先静听片刻。轻触或重触，再听声音怎样慢慢散开。</p>
      </div>
      <div className="rain-controls">
        <div className="music-line">
          <button
            className="primary"
            disabled={active}
            onClick={() => start(monitor)}
          >
            {trace ? "重新开始" : "开始试听"}
          </button>
          <button
            disabled={!active}
            onClick={() => void stream.current?.stop()}
          >
            停止
          </button>
          <span className="rain-time">
            {mode === "live" ? "实演" : mode === "replay" ? "重听" : "已停止"} ·{" "}
            {time(progress.seconds)} · 触碰 {progress.count} 次
          </span>
        </div>
        <div className="music-line" role="group" aria-label="切换监听">
          {(["A", "B"] as const).map((which) => (
            <button
              key={which}
              aria-pressed={monitor === which}
              onClick={() => listen(which)}
            >
              听 {which}
            </button>
          ))}
          <span className="muted">两版同步演化，切换不会从头播放。</span>
        </div>
        <div className="music-line">
          {(["light", "firm"] as const).map((t) => (
            <button
              key={t}
              disabled={!live}
              onClick={() => {
                if (!stream.current?.touch(t))
                  setError("触碰过密或试听已结束，这次未加入。");
                else setError("");
              }}
            >
              {t === "light" ? "轻触" : "重触"}
            </button>
          ))}
          <span className="muted">停手后等几秒再停止，留出余韵。</span>
        </div>
        {error && <div role="alert">{error}</div>}
      </div>
      <div className="rain-controls">
        <h2>同一组动作，从头对照</h2>
        <div className="music-line">
          {(["A", "B"] as const).map((which) => (
            <button
              key={which}
              disabled={!trace || active}
              onClick={() => start(which, trace)}
            >
              重听 {which}
            </button>
          ))}
          <span className="muted">
            {trace
              ? "上次实演 " +
                (trace.frames / 48000).toFixed(2) +
                " 秒 · " +
                trace.count +
                " 次触碰"
              : "停止实演后可重听，也可以全程不触碰。"}
          </span>
        </div>
        <p className="muted">
          每次最多 10
          分钟。仅在此页保留上次实演的时长和已合成的触碰，不录音。重新实演会替换记录。
        </p>
        {trace && (
          <>
            <div
              className="music-line"
              role="group"
              aria-label="你更想继续听哪版？"
            >
              <span>你更想继续听哪版？</span>
              {["A", "B", "都不喜欢", "听不出区别"].map((label) => (
                <button
                  key={label}
                  aria-pressed={choice === label}
                  onClick={() => setChoice(label)}
                >
                  {label}
                </button>
              ))}
            </div>
            {choice && (
              <p role="status">
                本轮 {linked}{" "}
                开启了共鸣体之间的能量传递，另一版关闭。选择仅本页可见。
              </p>
            )}
          </>
        )}
      </div>
    </section>
  );
}
