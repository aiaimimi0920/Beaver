import { useEffect, useMemo, useSyncExternalStore } from "react";
import { call } from "../api";
import { errorMessage } from "../notification-state";
import type { ReleaseCheck } from "./types";

type CandidateRead =
  | { kind: "idle" }
  | { kind: "reading"; last?: ReleaseCheck }
  | { kind: "ready"; check: ReleaseCheck }
  | { kind: "error"; message: string; last?: ReleaseCheck };
type Api = (method: string, input: unknown) => Promise<unknown>;
type Subscribe = (listener: () => void) => () => void;
type Schedule = (work: () => void, delay: number) => () => void;
interface Connection {
  inFlight: boolean;
  again: boolean;
  timer?: () => void;
}

const scheduleRead: Schedule = (work, delay) => {
  const timeout = setTimeout(work, delay);
  return () => clearTimeout(timeout);
};
const nonempty = (v: unknown): v is string =>
  typeof v === "string" && v.trim() !== "";

export function exactReleaseCheck(
  value: unknown,
  projectId: string,
  candidateId: string,
): ReleaseCheck {
  const check = value as Partial<ReleaseCheck> | null | undefined;
  if (
    !check ||
    check.projectId !== projectId ||
    check.id !== candidateId ||
    !nonempty(check.snapshotId) ||
    !nonempty(check.scopeId) ||
    !nonempty(check.preset) ||
    typeof check.ready !== "boolean"
  )
    throw new Error("读回的正式候选与当前项目、记录或固定范围不一致。");
  if (nonempty(check.integrityError)) throw new Error(check.integrityError);
  return check as ReleaseCheck;
}

export const lastReleaseCheck = (state: CandidateRead) =>
  state.kind === "ready"
    ? state.check
    : state.kind === "reading" || state.kind === "error"
      ? state.last
      : undefined;

/** A stale candidate can be shown as history but cannot authorize anything. */
export class FormalReleaseReader {
  private state: CandidateRead = { kind: "reading" };
  private connection?: Connection;
  private listeners = new Set<() => void>();

  constructor(
    private readonly projectId: string,
    private readonly candidateId: string,
    private readonly api: Api,
    private readonly schedule: Schedule = scheduleRead,
  ) {}

  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  connect(notify: Subscribe) {
    const connection: Connection = { inFlight: false, again: false };
    this.connection = connection;
    this.set({ kind: "reading" });
    const unsubscribe = notify(() => this.later(connection, 500));
    this.refresh();
    return () => {
      if (this.connection === connection) this.connection = undefined;
      connection.timer?.();
      unsubscribe();
    };
  }

  refresh = () => {
    const connection = this.connection;
    if (!connection) return;
    connection.timer?.();
    connection.timer = undefined;
    void this.read(connection);
  };

  private set(state: CandidateRead) {
    this.state = state;
    this.listeners.forEach((listener) => listener());
  }

  private later(connection: Connection, delay: number) {
    if (this.connection !== connection) return;
    connection.timer?.();
    connection.timer = this.schedule(() => {
      connection.timer = undefined;
      void this.read(connection);
    }, delay);
  }

  private async read(connection: Connection) {
    if (this.connection !== connection) return;
    if (connection.inFlight) {
      connection.again = true;
      return;
    }
    connection.inFlight = true;
    const last = lastReleaseCheck(this.state);
    if (this.state.kind !== "reading") this.set({ kind: "reading", last });
    try {
      const value = await this.api("validation.release.get", {
        projectId: this.projectId,
        releaseCheckId: this.candidateId,
      });
      if (this.connection !== connection || connection.again) return;
      const check = exactReleaseCheck(value, this.projectId, this.candidateId);
      this.set({ kind: "ready", check });
      if (
        !connection.timer &&
        check.items?.some((item) =>
          ["queued", "preparing", "running"].includes(item.status),
        )
      )
        this.later(connection, 2000);
    } catch (error) {
      if (this.connection === connection && !connection.again)
        this.set({ kind: "error", message: errorMessage(error), last });
    } finally {
      connection.inFlight = false;
      if (this.connection === connection && connection.again) {
        connection.again = false;
        this.refresh();
      }
    }
  }
}

const idle: CandidateRead = { kind: "idle" };
const getIdle = () => idle;
const noop = () => {};
const subscribeIdle = () => noop;

export function useFormalReleaseRead(projectId: string, candidateId?: string) {
  const reader = useMemo(
    () =>
      candidateId
        ? new FormalReleaseReader(projectId, candidateId, call)
        : null,
    [projectId, candidateId],
  );
  const state = useSyncExternalStore(
    reader?.subscribe ?? subscribeIdle,
    reader?.getSnapshot ?? getIdle,
    getIdle,
  );
  useEffect(
    () => reader?.connect((listener) => window.beaver.subscribe(listener)),
    [reader],
  );
  return { state, refresh: reader?.refresh ?? noop };
}
