type PlaybackMedia = Pick<
  HTMLVideoElement,
  | "paused"
  | "pause"
  | "currentTime"
  | "addEventListener"
  | "removeEventListener"
>;
type PlaybackDocument = Pick<
  Document,
  "hidden" | "addEventListener" | "removeEventListener"
>;

/** Retain the frame/time of an inline review without resuming it on return. */
export function guardEvidencePlayback(
  media: PlaybackMedia,
  owner: PlaybackDocument,
  active: boolean,
  remember?: (time: number) => void,
) {
  const pause = () => {
    if (!media.paused) media.pause();
  };
  const applyVisibility = () => {
    if (active && !owner.hidden) return;
    pause();
    if (Number.isFinite(media.currentTime)) remember?.(media.currentTime);
  };
  // A play requested just before navigation may arrive after the pane hides.
  media.addEventListener("play", applyVisibility);
  owner.addEventListener("visibilitychange", applyVisibility);
  applyVisibility();
  return () => {
    owner.removeEventListener("visibilitychange", applyVisibility);
    media.removeEventListener("play", applyVisibility);
    pause();
  };
}
