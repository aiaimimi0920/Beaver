import { z } from "zod";
import type {
  PreviewFrameReference,
  PublicationOperation,
} from "../../shared/object-publication";
import {
  savedSchema,
  type SavedPreviewFrame,
} from "../object-preview/saved-preview-frames";

type Context = { publication: PublicationOperation };
const id = z.string().regex(/^[A-Za-z0-9_.:-]{1,128}$/);
const summary = z.strictObject({
  schemaVersion: z.literal(1),
  status: z.literal("unverifiedChoices"),
  projectId: id,
  publicationRequestId: id,
  objectId: id,
  versionId: id,
  choices: z
    .array(
      z.strictObject({
        runId: id,
        frameId: id,
        path: z.string().min(1).max(4096),
        savedAt: z.string().min(1).max(128),
        regionCount: z.number().int().min(1).max(8),
      }),
    )
    .max(8),
});
export type PublicationFrameChoice = z.infer<typeof summary>["choices"][number];

export const referenceKey = ({ runId, frameId }: PreviewFrameReference) =>
  JSON.stringify({ runId, frameId });

export function sameFrame(
  first?: PreviewFrameReference,
  second?: PreviewFrameReference,
): boolean {
  return first?.runId === second?.runId && first?.frameId === second?.frameId;
}

export const referenceOf = (
  frame: SavedPreviewFrame,
): PreviewFrameReference => ({ runId: frame.runId, frameId: frame.id });

export function parsePublicationFrameChoices(raw: unknown, session: Context) {
  const result = summary.parse(raw);
  const op = session.publication;
  if (
    result.projectId !== op.request.projectId ||
    result.publicationRequestId !== op.request.requestId ||
    result.versionId !== op.versionId ||
    result.objectId !== op.request.target.objectId ||
    new Set(result.choices.map(referenceKey)).size !== result.choices.length
  )
    throw new Error("PREVIEW_FEEDBACK_CHOICE_SCOPE_MISMATCH");
  return result.choices;
}

export function parsePublicationFrames(
  raw: unknown,
  session: Context,
  reference?: PreviewFrameReference,
) {
  const frames = savedSchema.array().max(8).parse(raw);
  if (
    reference &&
    (frames.length !== 1 || !sameFrame(referenceOf(frames[0]!), reference))
  )
    throw new Error("PREVIEW_FEEDBACK_REFERENCE_MISMATCH");
  const op = session.publication;
  for (const frame of frames) {
    const target = frame.source.target;
    if (
      frame.projectId !== op.request.projectId ||
      frame.source.runId !== frame.runId ||
      !("versionId" in target) ||
      target.projectId !== op.request.projectId ||
      target.objectId !== op.request.target.objectId ||
      target.versionId !== op.versionId ||
      !frame.selection ||
      !frame.frame.frozen ||
      frame.selection.sha256 !== frame.frame.sha256 ||
      frame.selection.sequence !== frame.frame.sequence
    )
      throw new Error("PREVIEW_FEEDBACK_SOURCE_MISMATCH");
  }
  return frames;
}
