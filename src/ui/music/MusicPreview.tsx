import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { Audition, type Mode, type Solo, type Playing } from "./audition";
import { editCue } from "./cue-edits";
import { scoreGrid, cycleDrum, drumNames as names } from "./score-grid";
import { errorMessage } from "../notification-state";
import { MusicQuality } from "./MusicQuality";
import { useStudyPlayer } from "./StudyPlayback";
import { StudioControls } from "./StudioControls";
import { soloSource } from "./instrument-edits";
import { TrackControls } from "./TrackControls";
import { BackingControls } from "./BackingControls";
import { SectionControls } from "./SectionControls";
import { omitTrack } from "./track-edits";
import type { Edit } from "./draft-edit";
import { PerformanceControls } from "./PerformanceControls";
import { MelodyEditor } from "./MelodyEditor";
import { readMelody } from "./melody-grid";
import { compareMelody, triad } from "./melody-pitch";
import type { DrumChange } from "./task-comparison";

const labels = { explore: "探索", tension: "紧张" };
type OneShot = {
  label: string;
  bar: number;
  part: Solo;
  prepare: (source: string, edit: Edit) => Promise<string>;
};
const hits: Record<string, string> = { ".": "·", k: "底", s: "军", h: "镲" };
type Props = { text: string; captureReview?: (record: string) => void } & (
  | { baseline?: string; taskReview?: never; change?: (text: string) => void }
  | {
      baseline: string;
      taskReview: {
        drumBars: DrumChange[];
        merging?: boolean;
        openDraft?: (version: "before" | "after") => void;
      };
      change?: never;
    }
);

export function MusicPreview({
  text,
  baseline,
  change,
  taskReview,
  captureReview,
}: Props) {
  const [mode, setMode] = useState<Mode>(
    taskReview?.drumBars.length ? "tension" : "explore",
  );
  const [original, compare] = useState(false);
  useLayoutEffect(() => compare(false), [text, baseline]);
  const [repeat, loop] = useState(false);
  const draft = useMemo(() => readMelody(text), [text]);
  const prior = useMemo(
    () => (baseline === undefined ? undefined : readMelody(baseline)),
    [baseline],
  );
  const differences = useMemo(
    () =>
      prior && draft && text !== baseline
        ? compareMelody(prior, draft)
        : undefined,
    [draft, prior, text, baseline],
  );
  const [selected, select] = useState(() =>
    taskReview
      ? (taskReview.drumBars[0]?.bar ??
        Math.max(0, differences?.findIndex((item) => item.changed) ?? 0))
      : 0,
  );
  const [playing, setPlaying] = useState<Playing>();
  const [loading, setLoading] = useState(false);
  const [shot, setShot] = useState<string>();
  const [error, setError] = useState("");
  const session = useRef<Audition | null>(null);
  const comparable = baseline !== undefined && text !== baseline;
  const saved = comparable && original;
  const source = saved ? baseline : text;
  const grid = scoreGrid(source);
  const melody = saved ? prior : draft;
  const bars = melody?.bars ?? grid?.bars;
  const bar = bars?.[selected] ? selected : 0;
  const pattern = grid?.bars[bar]?.pattern;
  const changed = taskReview?.drumBars.find((row) => row.bar === bar)?.steps;
  const before = taskReview?.merging ? "当前稿" : "任务前";
  const after = taskReview?.merging ? "采纳预览" : "任务后";
  function stopAudition() {
    session.current?.close();
    session.current = null;
    setError("");
    setPlaying(undefined);
    setLoading(false);
    setShot(undefined);
  }
  const study = useStudyPlayer(
    source,
    stopAudition,
    !saved && change ? captureReview : undefined,
  );
  const reviewing = study.status?.playing;
  function stop() {
    stopAudition();
    study.reset();
  }
  useLayoutEffect(() => {
    setError("");
    setPlaying(undefined);
    setLoading(false);
    setShot(undefined);
    const hide = () => {
      if (document.hidden) stop();
    };
    document.addEventListener("visibilitychange", hide);
    return () => {
      document.removeEventListener("visibilitychange", hide);
      session.current?.close();
      session.current = null;
    };
  }, [source]);
  function listen(once?: OneShot) {
    if (session.current || reviewing) {
      stop();
      if (!once) return;
    }
    const music = window.beaver.music;
    if (!music?.render || document.hidden) return;
    setError("");
    setLoading(!once);
    setShot(once?.label);
    const failed = (e: unknown) => {
      stop();
      setError(errorMessage(e));
    };
    try {
      session.current = new Audition(
        new AudioContext(),
        music.render,
        source,
        mode,
        (now) => {
          setPlaying(now);
          setLoading(false);
        },
        failed,
        music.event,
        repeat,
      );
      if (once)
        void session.current.once(
          once.bar,
          once.part,
          (text) => once.prepare(text, music.edit),
          stop,
        );
      else void session.current.start(bar);
    } catch (e) {
      failed(e);
    }
  }
  function request(next: Mode) {
    if (shot || reviewing) stop();
    setMode(next);
    if (session.current) session.current.mode = next;
  }
  return (
    <div className="music-preview" role="group" aria-label="程序化乐谱">
      <div className="music-line">
        <button className="primary" onClick={() => listen()}>
          {playing || loading || shot || reviewing
            ? "停止"
            : bar
              ? `从第 ${bar + 1} 小节试听`
              : "试听"}
        </button>
        {(["explore", "tension"] as const).map((item) => (
          <button
            key={item}
            aria-pressed={mode === item}
            onClick={() => request(item)}
          >
            {labels[item]}
          </button>
        ))}
        <button
          disabled={!playing}
          onClick={() => void session.current?.pickup()}
        >
          拾取音
        </button>
        {comparable && (
          <button aria-pressed={saved} onClick={() => compare(!saved)}>
            {taskReview
              ? "切到" + (saved ? after : before)
              : saved
                ? "切回草稿"
                : "对比已保存版"}
          </button>
        )}
        {taskReview?.openDraft && (
          <button
            type="button"
            onClick={() => taskReview.openDraft?.(saved ? "before" : "after")}
          >
            {saved ? "用任务前版本另建草稿" : "用任务后版本另建草稿"}
          </button>
        )}
        <span role="status">
          {comparable &&
            (taskReview
              ? (saved ? before : after) + " · "
              : saved
                ? "已保存版（下方源码仍为草稿） · "
                : "草稿 · ")}
          {study.status?.playing
            ? "质检复听 · " + study.status.label
            : shot
              ? shot
              : loading
                ? "正在合成…"
                : bars && (
                    <>
                      {melody?.bpm ?? grid?.bpm} BPM ·{" "}
                      {playing ? (playing.bar % bars.length) + 1 + "/" : ""}
                      {bars.length} 小节
                    </>
                  )}
          {playing && mode !== playing.mode && " · 等待换段"}
        </span>
      </div>
      {error && <div role="alert">{error}</div>}
      {bars && (
        <div className="music-line music-bar">
          <select
            aria-label="编辑与试听小节"
            value={bar}
            onChange={(event) => {
              stop();
              select(Number(event.target.value));
            }}
          >
            {bars.map((_, i) => (
              <option key={i} value={i}>
                第 {i + 1} 小节
                {melody && " · " + triad(melody, melody.bars[i]!.root).symbol}
                {differences?.[i]?.changed && "（旋律或和弦有改动）"}
                {taskReview?.drumBars.some((row) => row.bar === i) &&
                  "（鼓点有改动）"}
              </option>
            ))}
          </select>
          <label>
            <input
              type="checkbox"
              checked={repeat}
              disabled={loading || !!playing || !!shot || reviewing}
              onChange={(e) => loop(e.target.checked)}
            />
            循环本小节
          </label>
          {repeat && (
            <small>固定谱内位置，可试拾取音。命名事件请用连续试听。</small>
          )}
        </div>
      )}
      {melody && (
        <MelodyEditor
          source={source}
          score={melody}
          bar={bar}
          diff={differences?.[bar]}
          change={saved ? undefined : change}
          cursor={playing ? () => session.current?.cursor() : undefined}
        />
      )}
      <SectionControls
        source={source}
        bar={bar}
        change={saved ? undefined : change}
        locate={(index) => {
          stop();
          select(index);
        }}
      />
      <PerformanceControls
        source={source}
        bar={playing?.bar ?? bar}
        change={saved ? undefined : change}
        audition={
          window.beaver.music?.event
            ? {
                stop,
                play: (cue, adding) =>
                  listen({
                    bar,
                    part: { event: cue.event },
                    label: "单独试听 · " + cue.event,
                    prepare: (text, edit) =>
                      editCue(
                        text,
                        adding ? { add: cue, signal: "" } : { update: cue },
                        edit,
                        true,
                      ),
                  }),
              }
            : undefined
        }
        trigger={
          playing && !repeat
            ? (name) => void session.current?.pickup(name)
            : undefined
        }
      />
      <BackingControls
        source={source}
        change={saved ? undefined : change}
        stop={stop}
        listen={(part, prepare) => {
          setMode(part);
          listen({
            bar,
            part,
            label: `第 ${bar + 1} 小节 · ${labels[part]} · ${prepare ? "伴奏预览" : "原编曲"}`,
            prepare: prepare ?? (async (text) => text),
          });
        }}
      />
      <TrackControls
        source={source}
        bar={bar}
        mode={mode}
        change={saved ? undefined : change}
        listen={(index, start, part, omit) => {
          select(start);
          setMode(part);
          listen({
            bar: start,
            part,
            label:
              "第 " +
              (start + 1) +
              " 小节 · " +
              labels[part] +
              " · " +
              (omit ? "不含" : "含") +
              "第 " +
              (index + 1) +
              " 轨",
            prepare: (text, edit) =>
              omit ? omitTrack(text, index, part, edit) : Promise.resolve(text),
          });
        }}
      />
      <StudioControls
        source={source}
        change={saved ? undefined : change}
        solo={
          window.beaver.music
            ? (id) =>
                listen({
                  bar,
                  part: "pickup",
                  label: "单独试听 · " + id,
                  prepare: (text, edit) => soloSource(text, id, edit),
                })
            : undefined
        }
        stopSolo={shot ? stop : undefined}
      />
      {window.beaver.music?.check && (
        <MusicQuality
          key={source}
          source={source}
          check={window.beaver.music.check}
          study={study}
        />
      )}
      {grid && (change || taskReview) && pattern && (
        <div className="music-line">
          <span>紧张鼓组 · 第 {bar + 1} 小节</span>
          <div className="music-steps">
            {[...pattern].map((hit, i) => (
              <button
                key={i}
                disabled={saved || !change}
                aria-label={"第 " + (i + 1) + " 格：" + names[hit]}
                title={taskReview ? "对比时只读" : "休止 → 底鼓 → 军鼓 → 镲"}
                data-hit={hit}
                data-changed={
                  changed?.some((step) => step.index === i) || undefined
                }
                onClick={() => {
                  request("tension");
                  change?.(cycleDrum(text, bar, i));
                }}
              >
                {hits[hit]}
              </button>
            ))}
          </div>
          {changed && (
            <span>
              {before} → {after}：
              {changed
                .map(
                  ({ index, before, after }) =>
                    `第 ${index + 1} 格 ${names[before]} → ${names[after]}`,
                )
                .join("，")}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
