import { z } from "zod";

export type Scenario =
  "compare" | "listen" | "brief" | "siege" | "sudden" | "live";
export type Signal = "ease" | "advance" | "press" | "resolve";
export const orchestrations = ["original", "ensemble"] as const;
export type Orchestration = (typeof orchestrations)[number];
type Playback = (
  { op: "start"; mode: Scenario } | { op: "replay"; id: number }
) & {
  orchestration: Orchestration;
  cues: boolean;
};
type Request =
  | Playback
  | { op: "control"; id: number; signal: Signal }
  | { op: "watch" | "stop" | "forget"; id: number };
export type BattleBridge = (request: Request) => Promise<unknown>;

export function supportsCues(mode: Scenario) {
  return mode !== "compare" && mode !== "listen";
}

export function playback(
  mode: Scenario,
  orchestration: Orchestration,
  cues: boolean,
  replayId?: number,
): Playback {
  const sound = { orchestration, cues: supportsCues(mode) && cues };
  return replayId === undefined
    ? { op: "start", mode, ...sound }
    : { op: "replay", id: replayId, ...sound };
}

const frames = z
  .number()
  .int()
  .min(0)
  .max(48000 * 300)
  .multipleOf(1200);
const ticket = z.object({ id: z.number().int().positive().max(0xffffffff) });
const status = z
  .strictObject({
    ...ticket.shape,
    orchestration: z.enum(orchestrations),
    ready: z.boolean(),
    done: z.boolean(),
    played: frames,
    total: frames,
    section: z.enum([
      "call",
      "theme",
      "answer",
      "rush",
      "space",
      "return",
      "end",
    ]),
    changes: z.number().int().min(0).max(513),
    canReplay: z.boolean(),
    error: z.string().nullable(),
  })
  .refine(
    (v) =>
      v.total > 0 &&
      v.played <= v.total &&
      (!v.canReplay || v.done) &&
      (v.error === null || v.done),
  );
export type BattleStatus = z.infer<typeof status>;

// UI polling is observation only. Neither progress callbacks nor a delayed
// JavaScript timer submit audio or decide the frame of a musical gesture.
export class BattleSession {
  private timer?: ReturnType<typeof setTimeout>;
  private disposed = false;
  private stopping = false;
  private request?: Playback;
  private id?: number;
  private last = 0;
  private done = false;

  constructor(
    private readonly send: BattleBridge,
    private readonly update: (s: BattleStatus) => void,
    private readonly fail: (e: unknown) => void,
  ) {}

  async open(request: Playback) {
    this.request = request;
    try {
      const response = await this.send(request);
      // Retain a valid ticket for cleanup even when the rest is malformed.
      this.id = ticket.parse(response).id;
      if (this.disposed) {
        await this.forget();
        return;
      }
      const first = this.read(response);
      if (this.stopping) await this.stop();
      if (!this.disposed) this.accept(first);
    } catch (e) {
      this.abort(e);
    }
  }

  private read(value: unknown) {
    const s = status.parse(value);
    if (!this.request || s.orchestration !== this.request.orchestration)
      throw new Error("试听版本与所选编制不符");
    if (s.error !== null && s.canReplay && this.request.op !== "replay")
      throw new Error("中断的首次试听没有可重听的输入");
    return s;
  }

  private accept(s: BattleStatus) {
    if (s.id !== this.id || s.played < this.last)
      throw new Error("战斗试听进度乱序");
    this.last = s.played;
    this.done = s.done;
    this.update(s);
    if (!s.done) this.timer = setTimeout(() => void this.watch(), 150);
  }

  private async watch() {
    if (!this.id || this.disposed) return;
    try {
      const next = await this.send({ op: "watch", id: this.id });
      if (!this.disposed) this.accept(this.read(next));
    } catch (e) {
      this.abort(e);
    }
  }

  async control(signal: Signal) {
    if (!this.id || this.disposed || this.done || this.stopping) return;
    const r = this.read(
      await this.send({ op: "control", id: this.id, signal }),
    );
    if (r.id !== this.id) throw new Error("战况输入回执错误");
  }

  async stop() {
    this.stopping = true;
    if (!this.id || this.disposed || this.done) return;
    const r = this.read(await this.send({ op: "stop", id: this.id }));
    if (r.id !== this.id) throw new Error("停止试听回执错误");
  }

  private async forget() {
    if (!this.id) return;
    const id = this.id;
    this.id = undefined;
    await this.send({ op: "forget", id });
  }

  private abort(e: unknown) {
    if (!this.disposed) this.fail(e);
    else console.error("战斗试听关闭失败", e);
    this.dispose();
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    clearTimeout(this.timer);
    void this.forget().catch((e) => console.error("战斗试听回收失败", e));
  }
}
