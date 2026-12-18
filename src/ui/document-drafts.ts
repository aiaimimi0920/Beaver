import { z } from "zod";
import type { DocumentEditorState } from "./document-read-intent";

const savedDrafts = z.record(
  z.string(),
  z.object({
    base: z.object({
      path: z.string(),
      text: z.string().max(512000),
      revision: z.string().nullable(),
    }),
    text: z.string().max(512000),
  }),
);

export function draftKey(projectId: string) {
  return "beaver.document-drafts.v1." + projectId;
}

function read(storage: Pick<Storage, "getItem">, key: string) {
  return savedDrafts.parse(JSON.parse(storage.getItem(key) ?? "{}"));
}

export function restoreEditor(
  key: string,
  initialDraft?: string,
  storage?: Pick<Storage, "getItem">,
): { editor: DocumentEditorState; unreadable: boolean } {
  let saved: z.infer<typeof savedDrafts>;
  try {
    saved = read(storage ?? localStorage, key);
  } catch {
    return {
      editor: { selected: "", documents: {}, drafts: {}, read: null },
      unreadable: true,
    };
  }
  const entries = Object.entries(saved);
  const documents = Object.fromEntries(entries.map(([k, v]) => [k, v.base]));
  return {
    unreadable: false,
    editor: {
      selected:
        initialDraft && Object.hasOwn(documents, initialDraft)
          ? initialDraft
          : "",
      documents,
      drafts: Object.fromEntries(entries.map(([k, v]) => [k, v.text])),
      read: null,
    },
  };
}

// Called synchronously on the task page while the editor is unmounted.
// Never treat an unreadable draft cache as empty when appending to it.
export function stageTaskScore(
  storage: Pick<Storage, "getItem" | "setItem">,
  projectId: string,
  source: { projectId: string; path: string },
  version: "before" | "after",
  text: string,
  id = crypto.randomUUID(),
) {
  if (!projectId || projectId !== source.projectId)
    throw new Error("项目已切换，请重新打开任务乐谱");
  const path = "music/task-" + version + "-" + id + ".bmus";
  const key = draftKey(projectId);
  const drafts = read(storage, key);
  if (path === source.path || Object.hasOwn(drafts, path))
    throw new Error("草稿路径冲突，请重试");
  drafts[path] = { base: { path, text: "", revision: null }, text };
  storage.setItem(key, JSON.stringify(drafts));
  return path;
}

type SavedScore = { path: string; text: string; revision: string };

function currentText(drafts: z.infer<typeof savedDrafts>, disk: SavedScore) {
  const draft = drafts[disk.path];
  if (!draft) return disk.text;
  const { base } = draft;
  if (
    base.path !== disk.path ||
    base.revision !== disk.revision ||
    base.text !== disk.text
  )
    throw new Error("本地草稿和项目版本不一致，请先在资料页核对。");
  return draft.text;
}

export function scoreTarget(
  storage: Pick<Storage, "getItem">,
  projectId: string,
  disk: SavedScore,
) {
  const drafts = read(storage, draftKey(projectId));
  return { projectId, disk, text: currentText(drafts, disk) };
}

// No await between the final cache check and the write. Keep the actual
// document revision as save baseline, never either of the task snapshots.
export function stageScoreEdit(
  storage: Pick<Storage, "getItem" | "setItem">,
  projectId: string,
  disk: SavedScore,
  target: ReturnType<typeof scoreTarget>,
  text: string,
) {
  if (
    !projectId ||
    projectId !== target.projectId ||
    disk.path !== target.disk.path ||
    disk.revision !== target.disk.revision ||
    disk.text !== target.disk.text
  )
    throw new Error("项目或乐谱版本已变，请重新打开对比。");
  const key = draftKey(projectId);
  const drafts = read(storage, key);
  if (currentText(drafts, disk) !== target.text)
    throw new Error("草稿已变，请重新打开对比。");
  drafts[disk.path] = { base: disk, text };
  storage.setItem(key, JSON.stringify(drafts));
  return disk.path;
}
