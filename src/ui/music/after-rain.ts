import { decodeStereo } from "./audition";

type Touch = "light" | "firm";
type Request =
  | { op: "open" }
  | {
      op: "pump";
      id: number;
      frame: number;
      coupled: boolean;
      touches: Touch[];
    }
  | { op: "close"; id: number };
export type RainBridge = (request: Request) => Promise<unknown>;

const rate = 48000;
const block = rate / 20;
const limit = 600 * rate;
// Keep a small queue across WebView/IPC scheduling stalls. Replay can
// tolerate a longer queue because it never accepts new gestures.
const blockSeconds = block / rate;
const startup = 2 * blockSeconds;
// Lives only on this page. The bundled rule, initial state and seed are
// fixed for this build; no audio or internal excitations go into the trace.
export type Trace = {
  frames: number;
  count: number;
  inputs: ReadonlyMap<number, Touch[]>;
};
export type Progress = { seconds: number; count: number; level: number };

function decode(ctx: AudioContext, raw: unknown, id: number, frame: number) {
  if (!(raw instanceof ArrayBuffer) || raw.byteLength !== 8 + block * 4)
    throw new Error("无谱试听数据长度错误");
  const view = new DataView(raw);
  if (view.getUint32(0, true) !== id || view.getUint32(4, true) !== frame)
    throw new Error("无谱试听会话或帧号错误");
  return decodeStereo(ctx, new DataView(raw, 8), block);
}

export class RainSession {
  private id?: number;
  private frame = 0;
  private next: Touch[] = [];
  private count = 0;
  private inputs = new Map<number, Touch[]>();
  private origin?: number;
  private timer?: ReturnType<typeof setTimeout>;
  private pending?: Promise<void>;
  private closed = false;

  constructor(
    private readonly ctx: AudioContext,
    private readonly send: RainBridge,
    public coupled: boolean,
    private readonly replay: Trace | undefined,
    private readonly progress: (value: Progress) => void,
    private readonly finish: (trace?: Trace, error?: unknown) => void,
  ) {}

  touch(t: Touch) {
    if (
      this.closed ||
      this.replay ||
      !this.id ||
      this.frame >= limit ||
      this.next.length >= 8
    )
      return false;
    this.next.push(t);
    return true;
  }

  start() {
    this.pending = this.open();
    this.pending.catch((e) => void this.stop(e));
    return this.pending;
  }

  private async open() {
    await this.ctx.resume();
    if (this.closed) return;
    const raw = await this.send({ op: "open" });
    if (!(raw instanceof ArrayBuffer) || raw.byteLength !== 4)
      throw new Error("无谱试听回执错误");
    this.id = new DataView(raw).getUint32(0, true);
    if (!this.id) throw new Error("无谱试听编号无效");
    if (!this.closed) await this.pump(this.id);
  }

  private async pump(id: number) {
    const frame = this.frame;
    const touches = this.replay
      ? (this.replay.inputs.get(frame) ?? [])
      : this.next;
    this.next = [];
    const raw = await this.send({
      op: "pump",
      id,
      frame,
      touches,
      coupled: this.coupled,
    });
    if (this.closed) return;
    const buffer = decode(this.ctx, raw, id, frame);
    this.origin ??= this.ctx.currentTime + startup;
    const at = this.origin + frame / rate;
    const late = this.ctx.currentTime - at;
    if (late > 0)
      throw new Error(
        `试听缓冲不足，音频块迟到 ${Math.ceil(late * 1000)} ms，已停止。请降低系统负载后重试。`,
      );
    const voice = this.ctx.createBufferSource();
    voice.buffer = buffer;
    voice.connect(this.ctx.destination);
    const end = this.replay?.frames ?? limit;
    this.frame += block;
    if (!this.replay && touches.length) this.inputs.set(frame, touches);
    this.count += touches.length;
    let power = 0;
    for (let c = 0; c < 2; c++) {
      const samples = buffer.getChannelData(c);
      for (const x of samples) power += x * x;
    }
    // Report played blocks, not the queue head. In particular a replay
    // must not display a touch several hundred milliseconds before it sounds.
    const count = this.count;
    voice.onended = () => {
      if (this.closed) return;
      this.progress({
        seconds: (frame + block) / rate,
        count,
        level: Math.sqrt(power / (block * 2)),
      });
      if (frame + block === end) void this.stop();
    };
    voice.start(at);
    if (this.frame < end) {
      const ahead = (this.replay ? 8 : 3) * blockSeconds;
      const delay =
        this.origin + this.frame / rate - this.ctx.currentTime - ahead;
      this.timer = setTimeout(
        () => {
          if (this.closed) return;
          this.pending = this.pump(id);
          this.pending.catch((e) => void this.stop(e));
        },
        Math.max(0, delay * 1000),
      );
    }
  }

  async stop(error?: unknown) {
    if (this.closed) return;
    this.closed = true;
    clearTimeout(this.timer);
    const closing = this.ctx.close().catch((e: unknown) => {
      error ??= e;
    });
    // A native ticket can arrive after dismissal. Always reclaim it, but
    // never schedule a late response or replace the trace during replay.
    await this.pending?.catch((e: unknown) => {
      error ??= e;
    });
    if (this.id) {
      try {
        await this.send({ op: "close", id: this.id });
      } catch (e) {
        error ??= e;
      }
    }
    await closing;
    const trace =
      !this.replay && this.frame && !error
        ? { frames: this.frame, inputs: this.inputs, count: this.count }
        : undefined;
    this.finish(trace, error);
  }
}
