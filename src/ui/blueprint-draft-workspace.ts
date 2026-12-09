import { useEffect, useSyncExternalStore } from "react";
import {
  blueprintProblems,
  blueprintSchema,
  defaultBlueprint,
  type BlueprintDraft,
  type ProjectBlueprint,
} from "../shared/project-blueprint";
import type { Project } from "../shared/types";

interface BlueprintSave {
  readonly id: string;
  readonly expectedRevision: number;
  readonly blueprint: ProjectBlueprint;
  readonly canonical: string;
  readonly submittedDraft: BlueprintDraft | undefined;
}

interface ProjectDraft {
  readonly draft?: BlueprintDraft;
  readonly pending?: BlueprintSave;
  readonly confirmed?: BlueprintDraft;
}

const emptyDraft: ProjectDraft = {};

function savedPlan(project: Project, confirmed?: BlueprintDraft) {
  const revision = project.blueprintRevision ?? 0;
  if (confirmed && confirmed.revision > revision)
    return { ...confirmed, saved: true };
  return {
    revision,
    value: project.blueprint ?? defaultBlueprint(project.design),
    saved: !!project.blueprint,
  };
}

export class BlueprintDraftWorkspace {
  #projects = new Map<string, ProjectDraft>();
  #listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.#listeners.add(listener);
    return () => this.#listeners.delete(listener);
  };

  snapshot(id: string): ProjectDraft {
    return this.#projects.get(id) ?? emptyDraft;
  }

  #set(id: string, entry: ProjectDraft) {
    if (entry.draft || entry.pending || entry.confirmed)
      this.#projects.set(id, entry);
    else this.#projects.delete(id);
    for (const listener of this.#listeners) listener();
  }

  observe(project: Project) {
    const entry = this.snapshot(project.id);
    if (
      entry.confirmed &&
      (project.blueprintRevision ?? 0) >= entry.confirmed.revision
    )
      this.#set(project.id, { ...entry, confirmed: undefined });
  }

  edit(project: Project, value: ProjectBlueprint) {
    const entry = this.snapshot(project.id);
    const revision =
      entry.draft?.revision ?? savedPlan(project, entry.confirmed).revision;
    this.#set(project.id, { ...entry, draft: { revision, value } });
  }

  discard(id: string) {
    const entry = this.snapshot(id);
    if (!entry.pending && entry.draft)
      this.#set(id, { ...entry, draft: undefined });
  }

  begin(project: Project): BlueprintSave | undefined {
    const entry = this.snapshot(project.id);
    const base = savedPlan(project, entry.confirmed);
    if (
      entry.pending ||
      (entry.draft ? entry.draft.revision !== base.revision : base.saved) ||
      !Number.isSafeInteger(base.revision + 1)
    )
      return;
    const blueprint = entry.draft?.value ?? base.value;
    const parsed = blueprintSchema.safeParse(blueprint);
    if (!parsed.success) return;
    const intent = {
      id: project.id,
      expectedRevision: base.revision,
      blueprint,
      canonical: JSON.stringify(parsed.data),
      submittedDraft: entry.draft,
    };
    this.#set(project.id, { ...entry, pending: intent });
    return intent;
  }

  confirm(intent: BlueprintSave, receipt: Project) {
    const entry = this.snapshot(intent.id);
    if (entry.pending !== intent) return false;
    const parsed = blueprintSchema.safeParse(receipt?.blueprint);
    const revision = receipt?.blueprintRevision;
    if (
      receipt?.id !== intent.id ||
      revision !== intent.expectedRevision + 1 ||
      !parsed.success ||
      JSON.stringify(parsed.data) !== intent.canonical
    )
      throw new Error("无法核对本次规划保存的回执，本地草稿仍保留。");
    const confirmed = { revision, value: parsed.data };
    let draft = entry.draft;
    if (draft === intent.submittedDraft) draft = undefined;
    else if (draft?.revision === intent.expectedRevision) {
      // Discard and a second save were blocked while pending. This draft is
      // the continuation of the submitted one, not an unseen remote revision.
      const { priorities, plannedFeatures, campaigns } = draft.value;
      draft = {
        revision,
        value: { ...confirmed.value, priorities, plannedFeatures, campaigns },
      };
    }
    this.#set(intent.id, { ...entry, confirmed, draft });
    return true;
  }

  finish(intent: BlueprintSave) {
    const entry = this.snapshot(intent.id);
    if (entry.pending === intent)
      this.#set(intent.id, { ...entry, pending: undefined });
  }
}

export function useBlueprintDraft(
  project: Project,
  workspace: BlueprintDraftWorkspace,
) {
  const read = () => workspace.snapshot(project.id);
  const entry = useSyncExternalStore(workspace.subscribe, read, read);
  useEffect(() => workspace.observe(project), [project, workspace]);
  const base = savedPlan(project, entry.confirmed);
  const value = entry.draft?.value ?? base.value;
  return {
    value,
    hasDraft: !!entry.draft,
    saved: base.saved,
    saving: !!entry.pending,
    stale: !!entry.draft && entry.draft.revision !== base.revision,
    problems: blueprintProblems(value),
    edit: (next: ProjectBlueprint) => workspace.edit(project, next),
    discard: () => workspace.discard(project.id),
    begin: () => workspace.begin(project),
    confirm: (intent: BlueprintSave, receipt: Project) =>
      workspace.confirm(intent, receipt),
    finish: (intent: BlueprintSave) => workspace.finish(intent),
  };
}

export type BlueprintDraftControls = ReturnType<typeof useBlueprintDraft>;
