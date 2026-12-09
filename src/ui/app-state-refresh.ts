import { useCallback, useEffect, useRef, useState } from "react";
import { call, type State } from "./api";
import { errorMessage } from "./notification-state";
import { useNotify } from "./Notifications";

interface Waiter {
  resolve: () => void;
  reject: (error: unknown) => void;
}

interface Batch {
  waiters: Waiter[];
  background: boolean;
}

export class AppStateRefreshCancelled extends Error {
  constructor() {
    super("工作区刷新已取消。");
  }
}

export function useAppStateRefresh() {
  const notify = useNotify();
  const [state, setState] = useState<State>();
  const [projectId, setProjectId] = useState("");
  const projectChoice = useRef({ id: "" });
  const selectProject = useCallback((id: string) => {
    if (projectChoice.current.id === id) return;
    projectChoice.current = { id };
    setProjectId(id);
  }, []);
  const refreshCurrent = useRef<() => Promise<void>>(async () => {
    throw new AppStateRefreshCancelled();
  });
  const refresh = useCallback(() => refreshCurrent.current(), []);
  useEffect(() => {
    const reads = new AppStateRefresh(
      async () => {
        const choice = projectChoice.current;
        return { choice, snapshot: await call<State>("state") };
      },
      ({ choice, snapshot }) => {
        const selected = projectChoice.current;
        const present = snapshot.projects.some((p) => p.id === selected.id);
        // A list read before the user switched or opened a project cannot
        // erase that explicit choice; recheck before applying the fallback.
        if (!present && choice !== selected) return false;
        setState(snapshot);
        if (!present) selectProject(snapshot.projects[0]?.id ?? "");
      },
      (error: unknown) => notify({ tone: "error", text: errorMessage(error) }),
    );
    refreshCurrent.current = reads.refresh;
    const unsubscribe = window.beaver.subscribe(reads.invalidate);
    reads.invalidate();
    return () => {
      unsubscribe();
      reads.close();
    };
  }, [notify, selectProject]);
  return { state, projectId, selectProject, refresh };
}

/** Coalesce shell-state reads without sharing a pre-action snapshot. */
export class AppStateRefresh<T> {
  private running?: Batch;
  private queued?: Batch;
  private closed = false;

  constructor(
    private readonly read: () => Promise<T>,
    private readonly publish: (snapshot: T) => false | void,
    private readonly backgroundError: (error: unknown) => void,
  ) {}

  invalidate = () => {
    if (this.closed) return;
    this.nextBatch().background = true;
    this.start();
  };

  refresh = (): Promise<void> => {
    if (this.closed) return Promise.reject(new AppStateRefreshCancelled());
    const batch = this.nextBatch();
    const result = new Promise<void>((resolve, reject) => {
      batch.waiters.push({ resolve, reject });
    });
    this.start();
    return result;
  };

  close = () => {
    this.closed = true;
    const error = new AppStateRefreshCancelled();
    for (const batch of [this.running, this.queued])
      for (const waiter of batch?.waiters ?? []) waiter.reject(error);
    this.running = this.queued = undefined;
  };

  private nextBatch(): Batch {
    return (this.queued ??= { waiters: [], background: false });
  }

  private start() {
    if (this.closed || this.running || !this.queued) return;
    this.running = this.queued;
    this.queued = undefined;
    void this.pull(this.running);
  }

  private carry(batch: Batch) {
    const next = this.nextBatch();
    next.waiters.push(...batch.waiters);
    next.background ||= batch.background;
  }

  private async pull(batch: Batch) {
    try {
      const snapshot = await this.read();
      if (this.closed) return;
      // An explicit refresh may follow a completed write. Only a read started
      // after that request can satisfy it; suppress the old snapshot entirely.
      if (this.queued?.waiters.length || this.publish(snapshot) === false) {
        this.carry(batch);
        return;
      }
      for (const waiter of batch.waiters) waiter.resolve();
    } catch (error) {
      if (this.closed) return;
      if (this.queued?.waiters.length) {
        this.carry(batch);
        return;
      }
      for (const waiter of batch.waiters) waiter.reject(error);
      if (batch.background && !batch.waiters.length)
        this.backgroundError(error);
    } finally {
      if (this.running === batch) {
        this.running = undefined;
        this.start();
      }
    }
  }
}
