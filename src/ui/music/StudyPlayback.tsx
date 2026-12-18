import { useLayoutEffect, useRef, useState } from "react";
import { errorMessage } from "../notification-state";
import { LiveSession } from "./live-session";
import { studyTake, type Study } from "./quality-study";

type Status =
  | { label: string; playing: true }
  | { label: string; playing: false; record: string }
  | { label: string; playing: false; error: string };

export function useStudyPlayer(
  source: string,
  stopAudition: () => void,
  capture?: (text: string) => void,
) {
  const [status, setStatus] = useState<Status>();
  const current = useRef<{ stream?: LiveSession } | null>(null);
  const send = window.beaver.music?.session;

  function release() {
    const previous = current.current;
    current.current = null;
    void previous?.stream?.close();
  }
  function reset() {
    release();
    setStatus(undefined);
  }

  useLayoutEffect(() => {
    setStatus(undefined);
    return release;
  }, [source]);

  async function play(study: Study) {
    if (!send || document.hidden) return;
    reset();
    stopAudition();
    const request: { stream?: LiveSession } = {};
    current.current = request;
    const { label, frames } = study;
    setStatus({ label, playing: true });
    try {
      const record = await studyTake(source, study);
      if (current.current !== request) return;
      let rendered = 0;
      const stream = new LiveSession(
        new AudioContext(),
        send,
        true,
        (frame) => {
          rendered = frame;
        },
        (_, error) => {
          if (current.current !== request) return;
          current.current = null;
          if (error || rendered !== frames) {
            setStatus({
              label,
              playing: false,
              error: error ? errorMessage(error) : "质检复听未完整播放。",
            });
          } else setStatus({ label, playing: false, record });
        },
        frames,
      );
      request.stream = stream;
      // LiveSession owns asynchronous open/pump failures and closes the
      // native slot even if an old open resolves after switching sides.
      void stream.start(record);
    } catch (reason) {
      if (current.current === request) {
        current.current = null;
        setStatus({ label, playing: false, error: errorMessage(reason) });
      }
    }
  }

  return { enabled: !!send, status, play, reset, capture };
}

export type StudyPlayer = ReturnType<typeof useStudyPlayer>;

export function StudyPlayback({
  player,
  choices,
}: {
  player?: StudyPlayer;
  choices: Study[];
}) {
  if (!player?.enabled) return null;
  const { status, capture } = player;
  const here = status && choices.some((item) => item.label === status.label);
  return (
    <div className="music-line">
      {choices.map((item) => {
        const active = status?.playing && item.label === status.label;
        return (
          <button
            type="button"
            key={item.label}
            aria-label={(active ? "停止复听 " : "复听 ") + item.label}
            aria-pressed={!!active}
            onClick={() => (active ? player.reset() : void player.play(item))}
          >
            {active ? "停止复听" : item.button}
          </button>
        );
      })}
      {here &&
        ("error" in status ? (
          <span role="alert">{status.error}</span>
        ) : (
          <>
            <span role="status">
              {status.playing ? "复听中" : "复听结束"} · {status.label}
            </span>
            {!status.playing && capture && (
              <button type="button" onClick={() => capture(status.record)}>
                另建质检演奏草稿
              </button>
            )}
          </>
        ))}
    </div>
  );
}
