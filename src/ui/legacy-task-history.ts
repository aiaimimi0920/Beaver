import type { TaskEvent } from "../shared/types";

export const taskHistoryIntervalMs = 1500;

export function tabReadsTaskHistory(tab: string, answering: boolean): boolean {
  return tab === "执行记录" || (tab === "对话" && !answering);
}

type ReadContext = {
  visible: boolean;
  running: boolean;
  showHistory: boolean;
  revision: string;
};

function shouldRead(context?: ReadContext): boolean {
  return !!context?.visible && (context.running || context.showHistory);
}

function sameEvents(left: TaskEvent[], right: TaskEvent[]): boolean {
  return (
    left.length === right.length &&
    left.every((event, index) => {
      const next = right[index];
      return (
        event.time === next?.time &&
        event.kind === next?.kind &&
        event.text === next?.text
      );
    })
  );
}

export class LegacyTaskHistory {
  private context?: ReadContext;
  private reading?: object;
  private state = { events: [] as TaskEvent[], failed: false };
  private listeners = new Set<() => void>();

  constructor(private readonly read: () => Promise<TaskEvent[]>) {}

  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  close = () => {
    this.context = undefined;
    this.reading = undefined;
  };

  observe = (context: ReadContext) => {
    const previous = this.context;
    this.context = context;
    if (!shouldRead(context)) {
      this.reading = undefined;
      return;
    }
    if (
      !shouldRead(previous) ||
      previous?.revision !== context.revision ||
      previous?.running !== context.running
    )
      return this.retry();
  };

  reconnect = () => {
    if (this.state.failed) return this.retry();
  };

  retry = () => {
    if (!shouldRead(this.context)) return;
    // A reopening, task transition or explicit retry must not wait on a
    // read from the previous context, including a stalled IPC response.
    this.reading = undefined;
    return this.poll();
  };

  poll = async (): Promise<void> => {
    if (!shouldRead(this.context) || this.reading) return;
    const read = {};
    this.reading = read;
    try {
      const result = await this.read();
      if (this.reading !== read) return;
      const events = sameEvents(this.state.events, result)
        ? this.state.events
        : result;
      this.update(events, false);
    } catch {
      if (this.reading === read) this.update(this.state.events, true);
    } finally {
      if (this.reading === read) this.reading = undefined;
    }
  };

  private update(events: TaskEvent[], failed: boolean) {
    if (events === this.state.events && failed === this.state.failed) return;
    this.state = { events, failed };
    for (const listener of this.listeners) listener();
  }
}
