import type { Evidence, ValidationRun } from "./types";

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

type TimelinePoint = Pick<Evidence, "id" | "kind" | "point" | "start" | "end">;
type Timeline = Pick<
  ValidationRun,
  "projectId" | "snapshotId" | "integrityError"
> & {
  evidence: readonly TimelinePoint[];
};
type ComparisonTimeline = Timeline & {
  baselineError?: string;
  baseline?: {
    integrityError: string | null;
    record: { snapshotId: string; source: string };
    run: Timeline;
  };
};
type SeekableMedia = Pick<
  HTMLVideoElement,
  "duration" | "readyState" | "seekable" | "error"
>;

function uniquePoint(
  points: readonly TimelinePoint[],
  point: string,
  kind: string,
) {
  let found: TimelinePoint | undefined;
  for (const entry of points) {
    if (entry.point !== point || entry.kind !== kind) continue;
    if (found) return undefined;
    found = entry;
  }
  return found;
}

function canSeek(clip: TimelinePoint, media: SeekableMedia, when: number) {
  const { readyState, error, duration, seekable } = media;
  if (
    !(readyState >= 1) ||
    error ||
    ![duration, clip.start, clip.end, when].every(Number.isFinite) ||
    duration <= 0 ||
    clip.start < 0 ||
    when < clip.start ||
    when > clip.end ||
    when > duration
  )
    return false;
  for (let i = 0; i < seekable.length; i++) {
    const start = seekable.start(i);
    const end = seekable.end(i);
    if (
      Number.isFinite(start) &&
      Number.isFinite(end) &&
      when >= start &&
      when <= end
    )
      return true;
  }
  return false;
}

/** Match an engine-written screenshot point, not another recording's wall time. */
export function pairedBaselineKeyframeTime({
  run,
  current,
  currentMedia,
  keyframe,
  displayedBaseline,
  baselineMedia,
}: {
  run: ComparisonTimeline;
  current: TimelinePoint;
  currentMedia: SeekableMedia;
  keyframe: TimelinePoint;
  displayedBaseline: TimelinePoint;
  baselineMedia: SeekableMedia;
}): number | undefined {
  const baseline = run.baseline;
  if (
    !baseline ||
    run.integrityError ||
    run.baselineError ||
    baseline.integrityError ||
    baseline.run.integrityError ||
    baseline.run.projectId !== run.projectId ||
    baseline.record.snapshotId !== baseline.run.snapshotId ||
    baseline.record.source !== "user" ||
    current.kind !== "video" ||
    displayedBaseline.kind !== "video" ||
    displayedBaseline.point !== current.point ||
    keyframe.kind !== "image" ||
    !keyframe.point ||
    uniquePoint(run.evidence, current.point, "video")?.id !== current.id ||
    uniquePoint(run.evidence, keyframe.point, "image")?.id !== keyframe.id ||
    !canSeek(current, currentMedia, keyframe.start)
  )
    return undefined;
  const clip = uniquePoint(baseline.run.evidence, current.point, "video");
  if (!clip || clip.id !== displayedBaseline.id) return undefined;
  const when = uniquePoint(
    baseline.run.evidence,
    keyframe.point,
    "image",
  )?.start;
  if (when === undefined || !canSeek(clip, baselineMedia, when))
    return undefined;
  return when;
}
