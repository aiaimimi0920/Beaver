import { useEffect, useId, useMemo, useState } from "react";
import type { PublicationPreview } from "../../shared/object-publication";
import type { ObjectPublication } from "./object-publication";
import { ObjectReworkImageSummary } from "./ObjectReworkImageSummary";
import { AttemptFramePicker } from "./AttemptFramePicker";
import { FrozenFeedbackImage } from "./FrozenFeedbackImage";
import type { FrozenFeedbackPng } from "./final-relocation-source";
import { FeedbackRelocationSummary } from "./FeedbackRelocationSummary";
import { PublishedFeedbackFrame } from "./PublishedFeedbackFrame";
import type { SavedPreviewFrame } from "../object-preview/saved-preview-frames";

type Feedback = PublicationPreview["feedback"][number];

export function ObjectPublicationFeedback({
  session,
  feedback,
  onLoaded,
  onImageLoaded,
}: {
  session: ObjectPublication;
  feedback: Feedback;
  onLoaded?: (frame: SavedPreviewFrame | undefined) => void;
  onImageLoaded?: (image: FrozenFeedbackPng | undefined) => void;
}) {
  const originalId = useId();
  const historyId = useId();
  const { review } = session;
  const scope = JSON.stringify([
    review.projectId,
    review.target.runId,
    review.target.attemptId,
    review.target.objectId,
    review.reviewRequestId,
    feedback.requestId,
    feedback.attemptId,
    feedback.origin,
    feedback.previewFrame,
    feedback.image,
    feedback.relocationRequirement?.sourceDigest,
  ]);
  const [disclosure, setDisclosure] = useState<{
    scope: string;
    visible: boolean;
  }>();
  const [history, setHistory] = useState("");
  const requiredOriginal = !!(
    (feedback.previewFrame && onLoaded) ||
    (feedback.image && onImageLoaded)
  );
  const open =
    disclosure?.scope === scope ? disclosure.visible : requiredOriginal;
  const historyScope = JSON.stringify([
    scope,
    feedback.relocation?.sourceAttemptId,
    feedback.relocation?.sourceFrame,
  ]);
  const showHistory = requiredOriginal ? history === historyScope : open;
  const toggleOriginal = () => setDisclosure({ scope, visible: !open });
  const viewer = useMemo(
    () => session.createFeedbackFile(feedback),
    [session, feedback.attemptId, feedback.origin?.runId],
  );
  useEffect(() => () => viewer.cancel(), [viewer]);
  return (
    <section aria-label="已保存返工反馈">
      <p>
        返工反馈（{feedback.attemptId}）：{feedback.feedback}
      </p>
      <ObjectReworkImageSummary image={feedback.image} />
      <FeedbackRelocationSummary relocation={feedback.relocation} />
      {feedback.relocation && (
        <>
          {requiredOriginal && (
            <button
              type="button"
              aria-expanded={showHistory}
              aria-controls={historyId}
              onClick={() => setHistory(showHistory ? "" : historyScope)}
            >
              {showHistory ? "收起历史映射来源帧" : "回看历史映射来源帧"}
            </button>
          )}
          <div id={historyId} key={historyScope} hidden={!showHistory}>
            {showHistory && (
              <AttemptFramePicker
                session={session}
                attemptId={feedback.relocation.sourceAttemptId}
                sourceRunId={feedback.origin?.runId}
                reference={feedback.relocation.sourceFrame}
                label="历史来源编号帧"
              />
            )}
          </div>
        </>
      )}
      {feedback.previewFrame && (
        <>
          <button
            type="button"
            aria-expanded={open}
            aria-controls={originalId + "-frame"}
            onClick={toggleOriginal}
          >
            {open ? "收起原始存档" : "回看原始存档与编号"}
          </button>
          <div id={originalId + "-frame"} key={scope} hidden={!open}>
            {(open || !!onLoaded) &&
              (feedback.origin?.publishedFrame ? (
                <PublishedFeedbackFrame
                  session={session}
                  feedback={feedback}
                  onLoaded={onLoaded}
                />
              ) : (
                <AttemptFramePicker
                  session={session}
                  attemptId={feedback.attemptId}
                  sourceRunId={feedback.origin?.runId}
                  reference={feedback.previewFrame}
                  onLoaded={onLoaded}
                />
              ))}
          </div>
        </>
      )}
      {feedback.later && (
        <p>
          后续中修：{feedback.later.title} · 验收：{feedback.later.acceptance}
          。发布时创建计划；图片位置须按新版本重新核对。
        </p>
      )}
      {feedback.image && (
        <>
          <button
            type="button"
            aria-expanded={open}
            aria-controls={originalId + "-image"}
            onClick={toggleOriginal}
          >
            {open ? "收起原始图片" : "回看原始图片与编号"}
          </button>
          <div id={originalId + "-image"} key={scope} hidden={!open}>
            {(open || !!onImageLoaded) && (
              <FrozenFeedbackImage
                viewer={viewer}
                image={feedback.image}
                onLoaded={onImageLoaded}
              />
            )}
          </div>
        </>
      )}
    </section>
  );
}
