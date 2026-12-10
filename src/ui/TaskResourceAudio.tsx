import { useLayoutEffect, useRef } from "react";

export function taskAudioRangeContains(ranges: TimeRanges, position: number) {
  for (let index = 0; index < ranges.length; index++) {
    if (position >= ranges.start(index) && position < ranges.end(index))
      return true;
  }
  return false;
}

export function TaskResourceAudio({
  url,
  name,
  visible,
  onError,
}: {
  url: string;
  name: string;
  visible: boolean;
  onError: () => void;
}) {
  const audio = useRef<HTMLAudioElement>(null);
  const saved = useRef<{ position: number; muted: boolean } | undefined>(
    undefined,
  );
  useLayoutEffect(() => {
    const player = audio.current;
    if (!player) return;
    const pause = () => {
      if (!player.paused) player.pause();
    };
    const keepBufferedCursor = (position: number, force: boolean) => {
      if (!force && position === player.currentTime) return;
      // A queued play can advance the clock by one frame after hiding.
      // Restore the old cursor only inside already buffered, seekable media.
      if (
        taskAudioRangeContains(player.buffered, position) &&
        taskAudioRangeContains(player.seekable, position)
      )
        player.currentTime = position;
    };
    const guard = (event?: Event) => {
      if (visible && !document.hidden) {
        if (saved.current) {
          pause();
          keepBufferedCursor(saved.current.position, false);
          player.muted = saved.current.muted;
          saved.current = undefined;
        }
        return;
      }
      saved.current ??= { position: player.currentTime, muted: player.muted };
      player.muted = true;
      pause();
      keepBufferedCursor(saved.current.position, event?.type === "play");
    };
    guard();
    document.addEventListener("visibilitychange", guard);
    player.addEventListener("play", guard);
    return () => {
      document.removeEventListener("visibilitychange", guard);
      player.removeEventListener("play", guard);
      pause();
    };
  }, [visible]);
  return (
    <audio ref={audio} aria-label={name} controls src={url} onError={onError} />
  );
}
