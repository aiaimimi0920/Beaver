import { z } from "zod";
import {
  objectTaskPlanSchema,
  objectTaskDraftSchema,
  objectTaskCommitReceiptSchema,
  type ObjectTaskCommitReceipt,
} from "../../shared/object-tasks";
import { parseObjectTaskSnapshot } from "../../shared/object-task-snapshot";
import type { DraftStorage } from "./object-import-draft";

const fieldsSchema = z.object({
  name: z.string().max(256),
  category: z.string().min(1).max(128),
  prompt: z.string().max(20000),
  acceptance: z.string().max(10000),
});
const savedSchema = z.object({
  version: z.literal(1),
  projectId: z.string(),
  id: z
    .string()
    .regex(/^generation-[A-Za-z0-9-]+$/)
    .max(100),
  fields: fieldsSchema,
  pending: z
    .object({
      plan: objectTaskPlanSchema,
      planRevision: z.number().int().nonnegative().nullable(),
    })
    .nullable(),
  receipt: objectTaskCommitReceiptSchema.nullable(),
});
type Saved = z.infer<typeof savedSchema>;
type Fields = Saved["fields"];
type Api = (method: string, input: unknown) => Promise<unknown>;
type Recovery =
  | { kind: "idle" | "checking" }
  | { kind: "retry" | "committed" | "copy" | "unknown"; note: string };
type Pending = NonNullable<Saved["pending"]>;

async function copiedGenerationId(projectId: string, originalId: string) {
  // Two views recovering the same obsolete request derive the same identity.
  // Native CAS/idempotence still prevents duplicate creation if they race.
  const bytes = new TextEncoder().encode(
    JSON.stringify(["beaver-generation-copy-v1", projectId, originalId]),
  );
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return (
    "generation-" +
    Array.from(hash, (n) => n.toString(16).padStart(2, "0")).join("")
  );
}
const message = (error: unknown) =>
  error instanceof Error ? error.message : String(error);

export class ObjectGenerationSession {
  private saved: Saved;
  private listeners = new Set<() => void>();
  private state: {
    saved: Saved;
    busy: boolean;
    unsavedEdits: boolean;
    error: string;
    recovery: Recovery;
  };
  private lastStored: string | null = null;
  private loadFailed = false;
  private unsavedEdits = false;
  private key: string;

  constructor(
    readonly projectId: string,
    private api: Api,
    private storage: DraftStorage,
    id = `generation-${crypto.randomUUID()}`,
  ) {
    this.key = `beaver.object-generation.v1.${projectId}`;
    this.saved = {
      version: 1,
      projectId,
      id,
      fields: { name: "", category: "模型", prompt: "", acceptance: "" },
      pending: null,
      receipt: null,
    };
    let error = "";
    try {
      const raw = storage.getItem(this.key);
      this.lastStored = raw;
      if (raw) {
        const saved = savedSchema.parse(JSON.parse(raw));
        if (saved.projectId !== projectId) throw new Error("草稿项目不匹配");
        this.saved = saved;
        if (saved.receipt) this.verifyReceipt(saved.receipt);
      }
    } catch (cause) {
      this.loadFailed = true;
      this.saved = { ...this.saved, receipt: null };
      error = `无法恢复草稿，请恢复本地存储后重新打开：${message(cause)}`;
    }
    this.state = {
      saved: this.saved,
      busy: false,
      unsavedEdits: false,
      error,
      recovery: { kind: "idle" },
    };
  }

  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
  private publish(
    busy = false,
    error = "",
    recovery: Recovery = { kind: "idle" },
  ) {
    this.state = {
      saved: this.saved,
      busy,
      unsavedEdits: this.unsavedEdits,
      error,
      recovery,
    };
    for (const listener of this.listeners) listener();
  }
  private assertStored() {
    if (this.loadFailed) throw new Error("草稿尚未恢复，已阻止操作");
    if (this.storage.getItem(this.key) !== this.lastStored)
      throw new Error("本地草稿已在其他窗口更新；未覆盖现有草稿");
  }
  private persist() {
    this.assertStored();
    const raw = JSON.stringify(this.saved);
    this.storage.setItem(this.key, raw);
    this.lastStored = raw;
    this.unsavedEdits = false;
  }
  edit(fields: Partial<Fields>) {
    if (
      this.state.busy ||
      this.saved.pending ||
      this.saved.receipt ||
      this.loadFailed
    )
      return;
    this.saved = { ...this.saved, fields: { ...this.saved.fields, ...fields } };
    this.unsavedEdits = true;
    this.retryDraftSave();
  }

  retryDraftSave = () => {
    if (
      !this.unsavedEdits ||
      this.state.busy ||
      this.loadFailed ||
      this.saved.pending ||
      this.saved.receipt
    )
      return false;
    try {
      this.persist();
      this.publish();
      return true;
    } catch (cause) {
      this.publish(false, "草稿未保存：" + message(cause));
      return false;
    }
  };
  newDraft() {
    if (!this.saved.receipt || this.state.busy) return;
    const previous = this.saved;
    this.saved = {
      ...this.saved,
      id: `generation-${crypto.randomUUID()}`,
      fields: { name: "", category: "模型", prompt: "", acceptance: "" },
      pending: null,
      receipt: null,
    };
    try {
      this.persist();
      this.publish();
    } catch (cause) {
      this.saved = previous;
      this.publish(false, message(cause));
    }
  }

  private exactDraft(raw: unknown, id: string, pending: Pending) {
    const draft = objectTaskDraftSchema.parse(raw);
    if (
      draft.projectId !== this.projectId ||
      draft.id !== id ||
      (draft.committedRequestId
        ? draft.committedRequestId !== id || draft.revision !== 2
        : draft.revision !== 1) ||
      draft.planRevision !== pending.planRevision ||
      JSON.stringify(draft.plan) !== JSON.stringify(pending.plan)
    ) {
      throw new Error("准备记录与冻结草稿不一致");
    }
    return draft;
  }

  private async inspectOriginal(): Promise<Recovery> {
    this.assertStored();
    const { id, pending } = this.saved;
    if (!pending || pending.planRevision === null)
      return {
        kind: "retry",
        note: "原请求尚未固定计划版本，可继续按原请求重试。",
      };
    const snapshot = parseObjectTaskSnapshot(
      await this.api("objectTask.snapshot", { projectId: this.projectId }),
      this.projectId,
    );
    // Read the exact draft after observing the advanced plan: a late old
    // request can no longer pass native CAS, and committed receipts lock
    // their draft atomically. A newer/foreign/malformed draft is not proof.
    const raw = await this.api("objectTask.getDraft", {
      projectId: this.projectId,
      draftId: id,
    });
    this.assertStored();
    const draft = raw === null ? null : this.exactDraft(raw, id, pending);
    if (draft?.committedRequestId)
      return {
        kind: "committed",
        note: "旧请求已提交。请按原请求找回回执，不要重复创建。",
      };
    const taskIds = new Set(pending.plan.tasks.map((task) => task.id));
    const objectIds = new Set(pending.plan.objects.map((object) => object.id));
    if (
      snapshot.planRevision < pending.planRevision ||
      snapshot.tasks.some(
        (task) =>
          taskIds.has(task.id) ||
          (task.objectId && objectIds.has(task.objectId)),
      )
    ) {
      throw new Error("当前计划与原请求的状态不一致，无法确认旧请求未提交");
    }
    if (snapshot.planRevision === pending.planRevision)
      return { kind: "retry", note: "计划版本未变化，可继续按原请求重试。" };
    return {
      kind: "copy",
      note: `计划已从版本 ${pending.planRevision} 更新到 ${snapshot.planRevision}。已核实旧请求未提交，且不能再提交。可保留原记录，另存为可编辑草稿。`,
    };
  }

  private recoveryFailed(cause: unknown) {
    this.publish(
      false,
      `无法核实旧请求：${message(cause)}。未创建新草稿；请先核对原记录。`,
      {
        kind: "unknown",
        note: "无法确认原请求状态，未提供复制入口。",
      },
    );
  }

  reconcile = async () => {
    if (
      this.state.busy ||
      !this.saved.pending ||
      this.saved.receipt ||
      this.loadFailed
    )
      return;
    this.publish(true, "", { kind: "checking" });
    try {
      this.publish(false, "", await this.inspectOriginal());
    } catch (cause) {
      this.recoveryFailed(cause);
    }
  };

  editableCopy = async (): Promise<boolean> => {
    if (
      this.state.busy ||
      this.state.recovery.kind !== "copy" ||
      !this.saved.pending ||
      this.saved.receipt
    )
      return false;
    const previous = this.saved;
    this.publish(true, "", { kind: "checking" });
    try {
      const proof = await this.inspectOriginal();
      if (proof.kind !== "copy") {
        this.publish(false, "", proof);
        return false;
      }
      const id = await copiedGenerationId(this.projectId, previous.id);
      this.assertStored();
      const archiveKey = this.key + ".replaced." + previous.id;
      const oldDraft = this.lastStored ?? JSON.stringify(previous);
      const archive = this.storage.getItem(archiveKey);
      if (archive !== null && archive !== oldDraft)
        throw new Error("原草稿的保留记录与当前请求不一致");
      if (archive === null) this.storage.setItem(archiveKey, oldDraft);
      this.saved = { ...previous, id, pending: null, receipt: null };
      this.persist();
      this.publish();
      return true;
    } catch (cause) {
      this.saved = previous;
      this.recoveryFailed(cause);
      return false;
    }
  };

  private verifyReceipt(receipt: ObjectTaskCommitReceipt) {
    const { id, pending } = this.saved;
    if (
      !pending ||
      receipt.projectId !== this.projectId ||
      receipt.requestId !== id ||
      receipt.draftId !== id ||
      receipt.draftRevision !== 1 ||
      receipt.previousPlanRevision !== pending.planRevision ||
      receipt.objectIds.length !== 1 ||
      receipt.objectIds[0] !== `${id}.object` ||
      receipt.runs.length !== 1 ||
      receipt.runs[0]?.projectId !== this.projectId ||
      receipt.runs[0]?.objectId !== `${id}.object` ||
      receipt.runs[0]?.mediumTaskId !== `${id}.medium` ||
      JSON.stringify([...receipt.taskIds].sort()) !==
        JSON.stringify(pending.plan.tasks.map((task) => task.id).sort())
    ) {
      throw new Error("生成回执身份不匹配；保留原请求以便重试");
    }
  }

  submit = async () => {
    if (this.state.busy || this.saved.receipt || this.loadFailed) return;
    this.publish(true);
    try {
      this.persist();
      const { id, fields } = this.saved;
      if (!this.saved.pending) {
        if (!fields.prompt.trim()) throw new Error("请输入任务描述");
        const name = fields.name.trim() || fields.prompt.trim().slice(0, 256);
        const common = {
          title: name,
          prompt: fields.prompt.trim(),
          acceptance: fields.acceptance,
          objectId: `${id}.object`,
        };
        const plan = objectTaskPlanSchema.parse({
          objects: [{ id: common.objectId, name, category: fields.category }],
          tasks: [
            {
              ...common,
              id: `${id}.medium`,
              position: 0,
              granularity: "medium",
              baseline: { basePolicy: "empty" },
            },
            {
              ...common,
              id: `${id}.fine`,
              position: 1,
              granularity: "fine",
              parentTaskId: `${id}.medium`,
              stageId: `${id}.stage`,
            },
          ],
        });
        this.saved = {
          ...this.saved,
          pending: { plan, planRevision: null },
        };
        // Freeze the exact identity and payload before the first remote write.
        this.persist();
      }
      if (this.saved.pending!.planRevision === null) {
        const snapshot = parseObjectTaskSnapshot(
          await this.api("objectTask.snapshot", { projectId: this.projectId }),
          this.projectId,
        );
        this.saved = {
          ...this.saved,
          pending: {
            ...this.saved.pending!,
            planRevision: snapshot.planRevision,
          },
        };
        this.persist();
      }
      const pending = this.saved.pending!;
      const input = { projectId: this.projectId, draftId: id };
      const remote = await this.api("objectTask.getDraft", input);
      this.assertStored();
      this.exactDraft(
        remote === null
          ? await this.api("objectTask.saveDraft", {
              ...input,
              expectedRevision: 0,
              expectedPlanRevision: pending.planRevision,
              plan: pending.plan,
            })
          : remote,
        id,
        pending,
      );
      this.assertStored();
      const receipt = objectTaskCommitReceiptSchema.parse(
        await this.api("objectTask.commit", {
          ...input,
          requestId: id,
          expectedDraftRevision: 1,
          expectedPlanRevision: pending.planRevision,
        }),
      );
      this.verifyReceipt(receipt);
      this.saved = { ...this.saved, receipt };
      this.persist();
      this.publish();
    } catch (cause) {
      this.publish(
        false,
        this.saved.receipt
          ? `已取得提交回执，但无法保存到本地：${message(cause)}。`
          : `提交未确认：${message(cause)}。重试使用原请求，不会另建一份对象。`,
      );
    }
  };
}
