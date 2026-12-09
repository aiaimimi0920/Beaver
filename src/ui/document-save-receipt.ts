import { z } from "zod";
import type { DocumentContents } from "./document-read-intent";

type DocumentSave = {
  id: string;
  path: string;
  text: string;
  revision: string | null;
};
const sha256 = z.string().regex(/^[a-f0-9]{64}$/);
const completedSave = z.object({
  id: z.uuid(),
  projectId: z.string(),
  title: z.string(),
  prompt: z.literal("人工编辑资料"),
  status: z.literal("completed"),
  baseline: z.unknown(),
  changes: z
    .array(
      z.object({ path: z.string(), before: sha256.optional(), after: sha256 }),
    )
    .max(1),
});

function matchesSave(raw: unknown, input: DocumentSave, nextRevision: string) {
  const parsed = completedSave.safeParse(raw);
  if (!parsed.success) return false;
  const { projectId, title, baseline, changes } = parsed.data;
  if (
    projectId !== input.id ||
    title !== `编辑资料 · ${input.path}` ||
    !baseline ||
    typeof baseline !== "object" ||
    Array.isArray(baseline)
  )
    return false;
  const existed = Object.hasOwn(baseline, input.path);
  if (
    input.revision === null
      ? existed
      : !existed || Reflect.get(baseline, input.path) !== input.revision
  )
    return false;
  const change = changes[0];
  return change
    ? change.path === input.path &&
        (change.before ?? null) === input.revision &&
        change.after === nextRevision
    : input.revision === nextRevision;
}

export async function saveExactDocument(
  input: DocumentSave,
  write: (input: DocumentSave) => Promise<unknown>,
  native: boolean,
): Promise<DocumentContents> {
  // Both writers remove one initial BOM and save UTF-8. Hash these exact
  // bytes, not a second read of the editable file after somebody could alter it.
  const bytes = new TextEncoder().encode(input.text.replace(/^\uFEFF/, ""));
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  const revision = Array.from(digest, (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
  const receipt = await write(input);
  // Only the legacy Electron API has a documented successful void reply.
  if (
    (native || receipt !== undefined) &&
    !matchesSave(receipt, input, revision)
  )
    throw new Error("无法核对资料的保存回执，草稿已保留，请核对文件后再保存。");
  return {
    path: input.path,
    revision,
    text: new TextDecoder("utf-8", { fatal: true }).decode(bytes),
  };
}
