import { z } from "zod";

const revision = z.string().regex(/^[a-f0-9]{64}$/);
const documentSchema = z.object({
  path: z.string(),
  text: z.string(),
  revision,
});
const draftSchema = documentSchema.extend({
  projectId: z.string().optional(),
  editId: z.uuid().optional(),
});
export type ResourceDocument = z.infer<typeof documentSchema>;
export type ResourceDraft = ResourceDocument & {
  editId: string;
  projectId: string;
};
export type ResourceDraftScope = {
  projectId: string;
  taskId: string;
  path: string;
};

function scopedKey(scope: ResourceDraftScope) {
  return (
    "beaver.task-document.v2." +
    JSON.stringify([scope.projectId, scope.taskId, scope.path])
  );
}

export function newResourceDraft(
  projectId: string,
  document: ResourceDocument,
): ResourceDraft {
  return { ...document, editId: crypto.randomUUID(), projectId };
}

export function readResourceDocument(path: string, raw: unknown) {
  const document = documentSchema.parse(raw);
  if (document.path !== path)
    throw new Error("读取的资料路径与当前选择不一致。");
  return document;
}

export async function getResourceDraft(
  storage: Storage,
  scope: ResourceDraftScope,
): Promise<ResourceDraft | null> {
  const scopeKey = scopedKey(scope);
  const scoped = storage.getItem(scopeKey);
  const raw =
    scoped ??
    storage.getItem("beaver.task-document." + scope.taskId + "." + scope.path);
  if (!raw) return null;
  const decoded = draftSchema.safeParse(JSON.parse(raw));
  if (
    !decoded.success ||
    decoded.data.path !== scope.path ||
    (decoded.data.projectId !== undefined &&
      decoded.data.projectId !== scope.projectId)
  )
    return null;
  // Read a pre-existing old cache without rewriting it. A bounded digest
  // gives that single legacy snapshot its own acknowledgement identity.
  const editId =
    decoded.data.editId ??
    Array.from(
      new Uint8Array(
        await crypto.subtle.digest("SHA-256", new TextEncoder().encode(raw)),
      ),
      (value) => value.toString(16).padStart(2, "0"),
    ).join("");
  if (editId && storage.getItem(scopeKey + ".settled") === editId) return null;
  return { ...decoded.data, projectId: scope.projectId, editId };
}

export function storeResourceDraft(
  storage: Storage,
  scope: ResourceDraftScope,
  draft: ResourceDraft,
) {
  // The document body is a single recoverable draft slot. Acknowledgement
  // never removes or rewrites this slot, even from another renderer.
  if (scope.path !== draft.path || scope.projectId !== draft.projectId) return;
  storage.setItem(scopedKey(scope), JSON.stringify(draft));
}

export async function settleResourceDraft(
  storage: Storage,
  scope: ResourceDraftScope,
  draft: ResourceDraft,
) {
  if (scope.path !== draft.path || scope.projectId !== draft.projectId) return;
  const current = await getResourceDraft(storage, scope);
  // Bound storage to one ID per exact scope. Concurrent renderer writes can
  // at worst leave a settled snapshot visible again, never discard raw edits.
  if (current?.editId === draft.editId)
    storage.setItem(scopedKey(scope) + ".settled", draft.editId);
}
