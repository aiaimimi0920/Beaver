import {
  parseQueueView,
  previewQueueMove,
  queueMoveSchema,
  queueReceiptSchema,
  type QueueView,
  type QueueMove,
  type QueueReceipt,
} from "../../shared/object-task-queue";
import { workspaceNotifications } from "./object-task-workspace-notifications";

type Api = (method: string, input: unknown) => Promise<unknown>;
interface State {
  phase: "loading" | "ready" | "submitting" | "failed";
  view: QueueView | null;
  proposal: QueueMove | null;
  receipt: QueueReceipt | null;
  error: string;
  retry: boolean;
}
type Pending =
  | { method: "objectTask.reorder"; input: QueueMove }
  | {
      method: "objectTask.enqueue";
      input: { projectId: string; taskIds: string[] };
    };

export class ObjectTaskQueueSession {
  private state: State = {
    phase: "loading",
    view: null,
    proposal: null,
    receipt: null,
    error: "",
    retry: false,
  };
  private listeners = new Set<() => void>();
  private generation = 0;
  private disposed = false;
  private pending: Pending | null = null;
  private readonly notifications = workspaceNotifications(
    () =>
      !this.disposed &&
      !this.pending &&
      !this.state.proposal &&
      this.state.phase !== "loading" &&
      this.state.phase !== "submitting",
    () => this.read(true),
  );
  constructor(
    readonly projectId: string,
    private api: Api,
    private requestId: () => string = () => crypto.randomUUID(),
  ) {}
  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
  private set(next: Partial<State>) {
    this.state = { ...this.state, ...next };
    for (const listener of this.listeners) listener();
    this.notifications.stateChanged();
  }
  cancel = () => {
    this.generation++;
    this.disposed = true;
    this.pending = null;
    this.notifications.cancel();
  };
  refresh = async () => {
    await this.read(false);
  };
  notified = () =>
    this.disposed ? Promise.resolve() : this.notifications.notified();

  private deferForPreview(notification: boolean): boolean {
    if (!notification || !this.state.proposal) return false;
    // The preview owns the exact version and anchors until explicitly resolved.
    // Fetch again afterward rather than replacing it with a stale read.
    void this.notifications.notified();
    return true;
  }

  private async read(notification: boolean): Promise<boolean> {
    if (this.disposed || this.pending || this.state.phase === "submitting")
      return false;
    const generation = ++this.generation;
    if (!notification)
      this.set({ phase: "loading", proposal: null, error: "", retry: false });
    if (generation !== this.generation) return false;
    try {
      const raw = await this.api("objectTask.queueView", {
        projectId: this.projectId,
      });
      if (generation !== this.generation) return false;
      const view = parseQueueView(raw, this.projectId);
      // Version is an optimistic mutation guard; only the whole parsed view
      // can establish that the rendered order, blockers, and states did not change.
      if (
        notification &&
        this.state.phase === "ready" &&
        JSON.stringify(view) === JSON.stringify(this.state.view)
      )
        return true;
      if (this.deferForPreview(notification)) return true;
      this.set({ phase: "ready", view, error: "", retry: false });
      return true;
    } catch (error) {
      if (generation !== this.generation || this.deferForPreview(notification))
        return false;
      this.set({ phase: "failed", error: String(error) });
      return false;
    }
  }
  preview = (taskId: string, index: number) => {
    if (
      this.disposed ||
      this.state.phase !== "ready" ||
      !this.state.view ||
      this.pending
    )
      return;
    try {
      const move = previewQueueMove(this.state.view, taskId, index);
      const proposal = queueMoveSchema.parse({
        projectId: this.projectId,
        taskId,
        expectedVersion: this.state.view.version,
        requestId: this.requestId(),
        previousTaskId: move.previousTaskId,
        nextTaskId: move.nextTaskId,
      });
      this.set({ proposal, error: "" });
    } catch (error) {
      this.set({ proposal: null, error: String(error) });
    }
  };
  discard = () => {
    if (!this.pending && this.state.phase === "ready")
      this.set({ proposal: null, error: "" });
  };
  confirm = async () => {
    if (
      this.disposed ||
      this.state.phase !== "ready" ||
      !this.state.proposal ||
      this.pending
    )
      return;
    this.pending = {
      method: "objectTask.reorder",
      input: structuredClone(this.state.proposal),
    };
    await this.submit();
  };
  enqueue = async (taskId: string) => {
    if (
      this.disposed ||
      this.state.phase !== "ready" ||
      this.state.proposal ||
      this.pending
    )
      return;
    this.pending = {
      method: "objectTask.enqueue",
      input: { projectId: this.projectId, taskIds: [taskId] },
    };
    await this.submit();
  };
  retry = async () => {
    if (this.state.retry && this.pending) await this.submit();
  };
  private async submit() {
    const pending = this.pending;
    if (!pending || this.state.phase === "submitting") return;
    const generation = ++this.generation;
    this.set({ phase: "submitting", error: "", retry: false });
    try {
      const response = await this.api(
        pending.method,
        structuredClone(pending.input),
      );
      if (generation !== this.generation) return;
      let receipt = this.state.receipt;
      if (pending.method === "objectTask.reorder") {
        receipt = queueReceiptSchema.parse(response);
        const parsed = queueMoveSchema.parse(pending.input);
        if (JSON.stringify(receipt.request) !== JSON.stringify(parsed))
          throw new Error("Queue receipt request mismatch");
      }
      this.pending = null;
      this.set({ phase: "ready", proposal: null, receipt });
      await this.refresh();
    } catch (error) {
      if (generation !== this.generation) return;
      const message = String(error);
      const rejected =
        /OBJECT_TASK_QUEUE_(VERSION_CONFLICT|ANCHOR_CONFLICT|BLOCKED_HEAD|NOT_REORDERABLE|REQUEST_CONFLICT)/.test(
          message,
        );
      if (rejected) this.pending = null;
      this.set({
        phase: "failed",
        retry: !rejected,
        proposal: null,
        error: rejected
          ? "队列已变化或移动被阻止，请刷新后重新确认。 " + message
          : "结果未确认，请按原请求重试。 " + message,
      });
    }
  }
}
