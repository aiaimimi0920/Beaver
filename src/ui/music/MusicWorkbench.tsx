import { useLayoutEffect, useRef, useState } from "react";
import { errorMessage } from "../notification-state";
import { LiveSession, type Downbeat, type MixPosition } from "./live-session";
import { LiveMixer } from "./MixerControls";
import { BindingPad } from "./BindingControls";
import { StrikePad } from "./StrikePad";
import { MusicPreview } from "./MusicPreview";
import { MusicQuality } from "./MusicQuality";
import { TakeComparison } from "./TakeComparison";
import { performanceControls, timing } from "./performance-controls";

type Props = {
  text: string;
  takes: Record<string, string>;
  baseline?: string;
  change: (text: string) => void;
  capture: (record: string) => void;
  captureVariant: (record: string) => void;
  captureReview: (record: string) => void;
  replay: boolean;
};

export function MusicWorkbench(props: Props) {
  const [mode, setMode] = useState<"score" | "live" | "compare">("score");
  const [input, select] = useState<File | string>();
  if (props.replay) return <Rehearsal {...props} />;
  if (!window.beaver.music?.session) return <MusicPreview {...props} />;
  return (
    <>
      <div className="music-line">
        <button
          aria-pressed={mode === "score"}
          onClick={() => setMode("score")}
        >
          编曲试听
        </button>
        <button aria-pressed={mode === "live"} onClick={() => setMode("live")}>
          实演与记录
        </button>
        <button
          aria-pressed={mode === "compare"}
          onClick={() => setMode("compare")}
        >
          对照重放
        </button>
      </div>
      {mode === "live" ? (
        <Rehearsal {...props} />
      ) : mode === "compare" ? (
        <TakeComparison
          source={props.text}
          takes={props.takes}
          input={input}
          select={select}
          capture={props.captureVariant}
        >
          {(take) => <Rehearsal {...props} replay text={take} comparing />}
        </TakeComparison>
      ) : (
        <MusicPreview {...props} />
      )}
    </>
  );
}

function Rehearsal({
  text,
  capture,
  replay,
  comparing,
}: Props & { comparing?: boolean }) {
  const rules = replay ? undefined : performanceControls(text);
  const [intensity, setIntensity] = useState(rules?.intensity ?? 0);
  const [running, setRunning] = useState(false);
  const [frame, setFrame] = useState(0);
  const [position, setPosition] = useState<Downbeat>();
  const [mix, setMix] = useState<MixPosition>();
  const [rejected, setRejected] = useState(0);
  const [error, setError] = useState("");
  const stream = useRef<LiveSession | null>(null);
  useLayoutEffect(() => {
    setRunning(false);
    setMix(undefined);
    setPosition(undefined);
    setFrame(0);
    setError("");
    setRejected(0);
    setIntensity(rules?.intensity ?? 0);
    const hide = () => {
      if (document.hidden) void stream.current?.close();
    };
    document.addEventListener("visibilitychange", hide);
    return () => {
      document.removeEventListener("visibilitychange", hide);
      void stream.current?.close();
      stream.current = null;
    };
  }, [text]);

  function start() {
    const bridge = window.beaver.music?.session;
    if (!bridge || stream.current || document.hidden) return;
    setError("");
    setRunning(true);
    setMix(undefined);
    setPosition(undefined);
    setFrame(0);
    setRejected(0);
    setIntensity(rules?.intensity ?? 0);
    try {
      const current = new LiveSession(
        new AudioContext(),
        bridge,
        replay,
        (now, refused, downbeat, levels) => {
          setFrame(now);
          setMix(levels);
          setRejected(refused);
          if (downbeat) setPosition(downbeat);
        },
        (take, reason) => {
          if (stream.current !== current) return;
          stream.current = null;
          setRunning(false);
          if (reason) setError(errorMessage(reason));
          if (take) capture(take);
        },
      );
      stream.current = current;
      void current.start(text);
    } catch (e) {
      setError(errorMessage(e));
      setRunning(false);
    }
  }

  const ready = running && frame > 0;
  return (
    <div className="music-preview" role="group" aria-label="实演与记录">
      <div className="music-line">
        {running ? (
          <button
            className="primary"
            onClick={() => void stream.current?.close(!replay)}
          >
            {replay ? "停止重放" : ready ? "结束并生成记录草稿" : "取消"}
          </button>
        ) : (
          <button className="primary" onClick={start}>
            {replay ? "重放演奏" : "开始实演"}
          </button>
        )}
        <span role="status">
          {running && !frame
            ? "正在合成…"
            : "已合成 " + (frame / 48000).toFixed(1) + " 秒"}
          {rejected > 0 && " · 拒绝 " + rejected + " 个操作"}
          {position &&
            " · " +
              (position.mode === "tension" ? "紧张" : "探索") +
              " · 第 " +
              position.bar +
              " 小节 → 谱内第 " +
              position.scoreBar +
              " 小节 " +
              (rules?.timeline[position.scoreBar - 1] ?? "")}
        </span>
      </div>
      {!replay && (
        <>
          <div className="music-line">
            <button
              disabled={!ready}
              onClick={() => stream.current?.input({ state: "explore" })}
            >
              探索
            </button>
            <button
              disabled={!ready}
              onClick={() => stream.current?.input({ state: "tension" })}
            >
              紧张
            </button>
            <button
              disabled={!ready}
              onClick={() => stream.current?.input({ trigger: "pickup" })}
            >
              拾取音
            </button>
            {rules?.cues.map(({ event, grid }, i) => (
              <button
                key={i}
                disabled={!ready}
                onClick={() => stream.current?.input({ trigger: event })}
              >
                {event} · {timing[grid]}
              </button>
            ))}
          </div>
          {rules && (
            <StrikePad
              key={text}
              cues={rules.cues}
              ready={ready}
              send={(strike) => stream.current?.input({ strike })}
            />
          )}
          {rules && (
            <BindingPad
              rules={rules.bindings}
              ready={ready}
              send={(binding) => stream.current?.input({ binding })}
            />
          )}
          {rules && (
            <div className="music-parameters">
              <label>
                手动强度 <output>{intensity}%</output>
                <input
                  type="range"
                  min={0}
                  max={100}
                  disabled={!ready}
                  value={intensity}
                  onChange={(e) => {
                    const value = e.target.valueAsNumber;
                    setIntensity(value);
                    stream.current?.input({ intensity: value / 100 });
                  }}
                />
              </label>
            </div>
          )}
        </>
      )}
      {mix && (
        <LiveMixer
          position={mix}
          send={
            !replay && ready
              ? (bus, value) => stream.current?.input({ mix: { bus, value } })
              : undefined
          }
        />
      )}
      {error && <div role="alert">{error}</div>}
      {replay && !comparing && window.beaver.music?.check && (
        <MusicQuality
          key={text}
          source={text}
          check={window.beaver.music.check}
          replay
        />
      )}
      <small>
        {replay
          ? "按记录内的乐谱和操作重放。保存资料后可随时重新打开，不需要原乐谱。"
          : "从头实演，按 100 ms 块接收操作。仅记录乐谱和指令，最多 10 分钟、2048 个事件。切页或编辑会丢弃未结束的实演。"}
      </small>
    </div>
  );
}
