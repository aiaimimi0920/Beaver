import type { Mode } from "./audition";
import type { Bus } from "./performance-controls";

export type Action =
  | { state: Mode }
  | { intensity: number }
  | { mix: { bus: Bus; value: number } }
  | { trigger: string }
  | { strike: { event: string; force: number; pan: number } }
  | { binding: { signal: string; value: number } };
export type StreamBridge = (
  request:
    | { op: "open"; source: string; replay: boolean }
    | { op: "pump"; id: number; frame: number; actions: Action[] }
    | { op: "close"; id: number; save: boolean },
) => Promise<unknown>;

const rate = 48000;
const limit = rate * 600;
export type MixPosition = Record<Bus | "duck", number>;
export type Downbeat = { bar: number; scoreBar: number; mode: Mode };

export async function openSession(
  send: StreamBridge,
  source: string,
  replay: boolean,
) {
  const raw = await send({ op: "open", source, replay });
  if (!(raw instanceof ArrayBuffer) || raw.byteLength !== 4)
    throw new Error("实演会话回执错误");
  const id = new DataView(raw).getUint32(0, true);
  if (!id) throw new Error("实演会话编号无效");
  return id;
}

function decode(
  ctx: AudioContext,
  raw: unknown,
  frame: number,
  count: number,
  expected?: number,
) {
  if (!(raw instanceof ArrayBuffer) || raw.byteLength < 28)
    throw new Error("实演数据格式错误");
  const view = new DataView(raw);
  const end = view.getUint32(4, true);
  const rejected = view.getUint32(8, true);
  const bar = view.getUint32(12, true);
  const scoreBar = view.getUint32(16, true);
  const flags = view.getUint32(20, true);
  const mode = flags & 1;
  const header = flags & 2 ? 40 : 24;
  const length = Math.min(end - frame, rate / 10);
  if (
    view.getUint32(0, true) !== frame ||
    rejected > count ||
    end > limit ||
    (expected !== undefined && end !== expected) ||
    length <= 0 ||
    flags > 3 ||
    (frame === 0 && bar !== 1) ||
    (bar === 0
      ? mode !== 0 || scoreBar !== 0
      : bar > 450 || scoreBar < 1 || scoreBar > 32 || mode > 1) ||
    raw.byteLength !== header + length * 4
  )
    throw new Error("实演帧数或顺序错误");
  let mix: MixPosition | undefined;
  if (header === 40) {
    const level = (offset: number) => {
      const v = view.getFloat32(offset, true);
      if (!(v >= 0 && v <= 1)) throw new Error("实演混音位置无效");
      return v;
    };
    mix = {
      music: level(24),
      ambience: level(28),
      effects: level(32),
      duck: level(36),
    };
  }
  const block = ctx.createBuffer(2, length, rate);
  for (let i = 0; i < 2; i++) {
    const data = block.getChannelData(i);
    for (let n = 0; n < length; n++)
      data[n] = view.getInt16(header + n * 4 + i * 2, true) / 32768;
  }
  const downbeat: Downbeat | undefined = bar
    ? { bar, scoreBar, mode: mode ? "tension" : "explore" }
    : undefined;
  return { block, end, rejected, length, downbeat, mix };
}

export class LiveSession {
  private id?: number;
  private timer?: ReturnType<typeof setTimeout>;
  private closed = false;
  private saving = false;
  private frame = 0;
  private origin?: number;
  private actions: Action[] = [];
  private rejected = 0;
  private inFlight?: Promise<void>;

  constructor(
    private readonly ctx: AudioContext,
    private readonly send: StreamBridge,
    private readonly replay: boolean,
    private readonly progress: (
      frame: number,
      rejected: number,
      downbeat?: Downbeat,
      mix?: MixPosition,
    ) => void,
    private readonly finish: (raw?: string, error?: unknown) => void,
    private total?: number,
  ) {}

  input(action: Action) {
    if (this.closed || this.replay || this.id === undefined) return;
    if ("intensity" in action || "mix" in action) {
      // Bindings can change a fader or be rejected. Preserve both sides.
      for (let i = this.actions.length - 1; i >= 0; i--) {
        const previous = this.actions[i]!;
        if ("binding" in previous) break;
        if (
          ("intensity" in previous && "intensity" in action) ||
          ("mix" in previous &&
            "mix" in action &&
            previous.mix.bus === action.mix.bus)
        ) {
          this.actions.splice(i, 1);
          break;
        }
      }
    }
    if (this.actions.length < 32) this.actions.push(action);
    else this.rejected++;
  }

  start(source: string) {
    this.inFlight = this.open(source);
    this.inFlight.catch((e) => void this.close(false, e));
    return this.inFlight;
  }

  private async open(source: string) {
    await this.ctx.resume();
    if (this.closed) return;
    this.id = await openSession(this.send, source, this.replay);
    if (!this.closed) await this.pump(this.id);
  }

  private async pump(id: number) {
    const actions = this.actions;
    this.actions = [];
    const raw = await this.send({ op: "pump", id, frame: this.frame, actions });
    if (this.closed && !this.saving) return;
    const { block, end, rejected, length, downbeat, mix } = decode(
      this.ctx,
      raw,
      this.frame,
      actions.length,
      this.total,
    );
    this.rejected += rejected;
    this.total = end;
    if (this.saving) {
      this.frame += length;
      this.progress(this.frame, this.rejected, downbeat, mix);
      return;
    }
    this.origin ??= this.ctx.currentTime + 0.055;
    const at = this.origin + this.frame / rate;
    if (at < this.ctx.currentTime)
      throw new Error("实演缓冲不足，请关闭其他负载后重试");
    const voice = this.ctx.createBufferSource();
    voice.buffer = block;
    voice.connect(this.ctx.destination);
    this.frame += length;
    if (this.frame === end) {
      voice.onended = () => void this.close(!this.replay);
    } else {
      const delay =
        this.origin + this.frame / rate - this.ctx.currentTime - 0.085;
      this.timer = setTimeout(
        () => {
          if (this.closed) return;
          this.inFlight = this.pump(id);
          this.inFlight.catch((e) => void this.close(false, e));
        },
        Math.max(0, delay * 1000),
      );
    }
    voice.start(at);
    this.progress(this.frame, this.rejected, downbeat, mix);
  }

  async close(save = false, error?: unknown) {
    if (this.closed) return;
    this.closed = true;
    this.saving = save && !this.replay && this.frame > 0 && !error;
    clearTimeout(this.timer);
    const stop = () =>
      this.ctx.close().catch((e: unknown) => {
        error ??= e;
      });
    const closing = this.saving ? undefined : stop();
    let text: string | undefined;
    try {
      await this.inFlight?.catch((e: unknown) => {
        error ??= e;
      });
      if (this.id) {
        // A click followed immediately by Save can still be waiting for the
        // next 100 ms block. Drain it once at the confirmed native frame.
        if (
          this.saving &&
          !error &&
          this.actions.length &&
          this.frame < limit
        ) {
          await this.pump(this.id).catch((e: unknown) => {
            error ??= e;
          });
        }
        const keep = this.saving && !error;
        const raw = await this.send({ op: "close", id: this.id, save: keep });
        if (keep) {
          if (
            !(raw instanceof ArrayBuffer) ||
            !raw.byteLength ||
            raw.byteLength > 262144
          )
            throw new Error("演奏记录回执错误");
          text = new TextDecoder("utf-8", { fatal: true }).decode(raw);
          if (JSON.parse(text)?.format !== "beaver.take/1")
            throw new Error("演奏记录格式错误");
        }
      }
    } catch (e) {
      error ??= e;
      text = undefined;
    }
    await (closing ?? stop());
    this.finish(text, error);
  }
}
