import { useLayoutEffect, useRef, useState } from "react";
import { AfterRain } from "./AfterRain";
import type { RainBridge } from "./after-rain";
import {
  BattleSession,
  orchestrations,
  playback,
  supportsCues,
  type BattleBridge,
  type BattleStatus,
  type Orchestration,
  type Scenario,
  type Signal,
} from "./battle";
import { errorMessage } from "../notification-state";

export function MusicRoom({
  rain,
  battle,
}: {
  rain: RainBridge;
  battle?: BattleBridge;
}) {
  const [north, setNorth] = useState(true);
  if (!battle) return <AfterRain bridge={rain} />;
  return (
    <div className="music-room">
      <div className="music-line room-tabs" role="group" aria-label="试听作品">
        <button aria-pressed={north} onClick={() => setNorth(true)}>
          朔风行
        </button>
        <button aria-pressed={!north} onClick={() => setNorth(false)}>
          雨停以后
        </button>
      </div>
      {north ? <NorthWind bridge={battle} /> : <AfterRain bridge={rain} />}
    </div>
  );
}

const scenarios = [
  [
    "compare",
    "主题对照",
    "35 秒",
    "从鼓引听到主题再现，留意拨弦上行时，谁来接这一句。",
  ],
  ["listen", "只听配乐", "90 秒", "不操作，听主题如何出现、展开和回来。"],
  ["brief", "短战", "24 秒", "由推进到紧迫，再慢慢缓和。"],
  ["siege", "持久战", "3 分钟", "反复升压与喘息，留意久听是否疲劳。"],
  ["sudden", "骤停", "12 秒", "第 9 秒给出结束信号，听它如何落定。"],
  ["live", "自由演奏", "最多 5 分钟", "随时改变战况，按「收束」听完尾声。"],
] as const;
const versions = { original: "原版", ensemble: "合奏版" };
const phases = {
  call: "鼓引",
  theme: "起势",
  answer: "应答",
  rush: "疾行",
  space: "留白",
  return: "主题再现",
  end: "收束",
};
const actions = [
  ["ease", "缓和"],
  ["advance", "推进"],
  ["press", "紧迫"],
  ["resolve", "收束"],
] as const;
function time(frame: number) {
  const s = Math.floor(frame / 48000);
  return [Math.floor(s / 60), s % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}

function NorthWind({ bridge }: { bridge: BattleBridge }) {
  const [scenario, setScenario] = useState<Scenario>("compare");
  const [orchestration, setOrchestration] = useState<Orchestration>("ensemble");
  const [cues, setCues] = useState(false);
  const [status, setStatus] = useState<BattleStatus & { cues: boolean }>();
  const [playing, setPlaying] = useState(false);
  const [replay, setReplay] = useState(false);
  const [error, setError] = useState("");
  const [closing, setClosing] = useState(false);
  const session = useRef<BattleSession | null>(null);
  const active = scenarios.find(([name]) => name === scenario)!;
  const live =
    playing &&
    !replay &&
    scenario === "live" &&
    status?.ready &&
    !closing &&
    status.section !== "end";

  function stop() {
    const s = session.current;
    if (!s) return;
    setClosing(true);
    void s.stop().catch((e) => {
      if (session.current === s) {
        setClosing(false);
        setError(errorMessage(e));
      }
    });
  }

  useLayoutEffect(() => {
    const hide = () => {
      if (document.hidden) stop();
    };
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("pagehide", stop);
    return () => {
      document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("pagehide", stop);
      session.current?.dispose();
      session.current = null;
    };
  }, []);

  function start(again: boolean) {
    if (playing || document.hidden) return;
    if (again && !status?.canReplay) return;
    const request = playback(
      scenario,
      orchestration,
      cues,
      again ? status?.id : undefined,
    );
    setPlaying(true);
    setReplay(again);
    setClosing(false);
    setError("");
    setStatus(undefined);
    const s = new BattleSession(
      bridge,
      (next) => {
        if (session.current !== s) return;
        setStatus({ ...next, cues: request.cues });
        if (next.done) {
          setPlaying(false);
          setClosing(false);
          setError(next.error ?? "");
        }
      },
      (e) => {
        if (session.current !== s) return;
        setError(errorMessage(e));
        setPlaying(false);
        setClosing(false);
      },
    );
    session.current = s;
    void s.open(request);
  }

  function control(signal: Signal) {
    const s = session.current;
    if (!s || !live) return;
    setError("");
    void s.control(signal).catch((e) => {
      if (session.current === s) setError(errorMessage(e));
    });
  }

  return (
    <section className="north-wind" aria-label="原创战斗配乐">
      <header className="north-cover">
        <svg
          viewBox="0 0 640 220"
          preserveAspectRatio="xMaxYMid slice"
          aria-hidden="true"
        >
          <circle cx="480" cy="104" r="77" fill="#db643b" />
          <path
            fill="#332727"
            d="M70 220L260 128L309 140L381 85L434 120L480 115L563 53L610 82L640 60V220Z"
          />
          <path
            fill="#201e20"
            d="M60 220L290 176L380 131L425 150L502 102L536 115L609 69L640 81V220Z"
          />
          <path
            fill="#100f13"
            d="M0 220L305 185L342 158L427 178L517 146L555 151L640 91V220Z"
          />
          <g stroke="#131115" strokeWidth="3" fill="#191419">
            <path d="M469 171L464 57M464 65Q430 84 398 60Q377 48 338 62Q388 60 415 87Q443 100 465 89Z" />
            <path d="M549 158L545 104M545 109Q517 125 487 105Q522 132 546 124Z" />
          </g>
        </svg>
        <span>原创战斗配乐 · 本地实时合成</span>
        <h1>朔风行</h1>
        <p>战鼓领奏，拨弦回应。听听主题回来时有何不同。</p>
      </header>
      <div className="north-panel">
        <div
          className="music-line north-modes"
          role="group"
          aria-label="演奏情境"
        >
          {scenarios.map(([mode, label, length]) => (
            <button
              key={mode}
              disabled={playing}
              aria-pressed={mode === scenario}
              onClick={() => {
                if (mode !== scenario) {
                  session.current?.dispose();
                  session.current = null;
                  setScenario(mode);
                  setStatus(undefined);
                  setError("");
                }
              }}
            >
              {label}
              <small>{length}</small>
            </button>
          ))}
        </div>
        <p className="muted">{active[3]}</p>
        <div
          className="music-line north-versions"
          role="group"
          aria-label="演奏编制"
        >
          <span>{status?.done ? "下次试听" : "演奏编制"}</span>
          {orchestrations.map((version) => (
            <button
              key={version}
              disabled={playing}
              aria-pressed={version === orchestration}
              onClick={() => setOrchestration(version)}
            >
              {versions[version]}
            </button>
          ))}
          {supportsCues(scenario) && (
            <label>
              <input
                type="checkbox"
                checked={cues}
                disabled={playing}
                onChange={(e) => setCues(e.target.checked)}
              />
              叠加操作提示音
            </label>
          )}
        </div>
        <div className="north-meter">
          <span>
            {status && (
              <>
                {versions[status.orchestration]}
                {status.cues && "＋提示音"} ·{" "}
              </>
            )}
            {playing
              ? closing
                ? "正在停止"
                : !status?.ready
                  ? "准备设备"
                  : replay
                    ? "重听中"
                    : "演奏中"
              : error
                ? "试听中断"
                : status
                  ? status.played === status.total
                    ? "播放完毕"
                    : "已停止"
                  : "准备就绪"}
          </span>
          <span>{status?.ready && phases[status.section]}</span>
          <span>
            {time(status?.played ?? 0)}
            {status ? " / " + time(status.total) : ""}
          </span>
        </div>
        <progress
          aria-label="实际播放进度"
          value={status?.played ?? 0}
          max={status?.total || 1}
        />
        <div className="music-line">
          <button
            className="primary"
            disabled={playing}
            onClick={() => start(false)}
          >
            开始试听
          </button>
          <button disabled={!playing || closing} onClick={stop}>
            停止
          </button>
          <button
            disabled={playing || !status?.canReplay}
            onClick={() => start(true)}
          >
            同输入重听
          </button>
        </div>
        {scenario === "live" && (
          <div className="music-line" role="group" aria-label="改变战况">
            {actions.map(([key, label]) => (
              <button key={key} disabled={!live} onClick={() => control(key)}>
                {label}
              </button>
            ))}
          </div>
        )}
        {error && (
          <div role="alert">
            {error}
            {status?.canReplay && "（已保留原输入，可再次重听）"}
          </div>
        )}
      </div>
      <p className="muted">
        停止后换一版，点「同输入重听」比较相同战况。切换情境、作品或离页会清除本次输入。
      </p>
    </section>
  );
}
