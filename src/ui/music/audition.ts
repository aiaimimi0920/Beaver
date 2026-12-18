export type Mode = "explore" | "tension";
export type Part = Mode | "pickup";
export type Solo = Part | { event: string };
export type Render = (
  source: string,
  bar: number,
  part: Part,
) => Promise<unknown>;
export type Playing = { bar: number; mode: Mode };
export type RenderEvent = (
  source: string,
  bar: number,
  offset: number,
  name: string,
) => Promise<unknown>;
type Scheduled = Playing & { at: number; frames: number; cost: number };

const rate = 48000;

// Only the native program renders. No file decoding, transport log, URL or media cache.
export function stereoBlock(ctx: BaseAudioContext, raw: unknown, part: Part) {
  if (!(raw instanceof ArrayBuffer) || raw.byteLength % 4 !== 0)
    throw new Error("试听数据格式错误");
  const frames = raw.byteLength / 4;
  if (part === "pickup" ? frames !== 28800 : frames < 64000 || frames > 192000)
    throw new Error("试听数据长度错误");
  return decodeStereo(ctx, new DataView(raw), frames);
}

// Each transport validates its own header, sequence and exact payload size.
export function decodeStereo(
  ctx: BaseAudioContext,
  data: DataView,
  frames: number,
) {
  const buffer = ctx.createBuffer(2, frames, rate);
  for (let c = 0; c < 2; c++) {
    const channel = buffer.getChannelData(c);
    for (let i = 0; i < frames; i++)
      channel[i] = data.getInt16(4 * i + 2 * c, true) / 32768;
  }
  return buffer;
}

export class Audition {
  private closed = false;
  private timer?: ReturnType<typeof setTimeout>;
  private pending?: Scheduled;
  private current?: Scheduled;
  private cueBusy = false;
  private lastCue = -1;

  constructor(
    private readonly ctx: AudioContext,
    private readonly render: Render,
    private readonly source: string,
    public mode: Mode,
    private readonly update: (playing: Playing) => void,
    private readonly error: (error: unknown) => void,
    private readonly event?: RenderEvent,
    private readonly repeatBar = false,
  ) {}

  async start(firstBar = 0) {
    try {
      await this.ctx.resume();
      if (!this.closed) await this.enqueue(firstBar);
    } catch (reason) {
      this.fail(reason);
    }
  }

  async once(
    bar: number,
    part: Solo,
    prepare: (source: string) => Promise<string>,
    done: () => void,
  ) {
    try {
      await this.ctx.resume();
      if (this.closed) return;
      const source = await prepare(this.source);
      if (this.closed) return;
      const raw =
        typeof part === "string"
          ? await this.render(source, bar, part)
          : await this.soloCue(source, bar, part.event);
      if (this.closed) return;
      const voice = this.play(
        stereoBlock(this.ctx, raw, typeof part === "string" ? part : "pickup"),
        0,
      );
      voice.onended = () => {
        if (this.closed) return;
        this.close();
        done();
      };
    } catch (reason) {
      this.fail(reason);
    }
  }

  private async soloCue(source: string, bar: number, name: string) {
    if (!this.event) throw new Error("当前宿主不支持交互音效");
    const raw = await this.event(source, bar, 0, name);
    // All grids are due at offset zero. Never silently drop a nonzero wait.
    if (
      !(raw instanceof ArrayBuffer) ||
      raw.byteLength !== 4 + 28800 * 4 ||
      new DataView(raw).getUint32(0, true) !== 0
    )
      throw new Error("事件独奏的长度或起音错误");
    return raw.slice(4);
  }

  private fail(reason: unknown) {
    if (this.closed) return;
    this.close();
    this.error(reason);
  }

  close() {
    if (this.closed) return;
    this.closed = true;
    clearTimeout(this.timer);
    void this.ctx
      .close()
      .catch((reason: unknown) => console.error("关闭试听失败", reason));
  }

  private play(buffer: AudioBuffer, at: number) {
    const voice = this.ctx.createBufferSource();
    voice.buffer = buffer;
    voice.connect(this.ctx.destination);
    voice.start(at);
    return voice;
  }

  private async enqueue(bar: number, at?: number) {
    const mode = this.mode;
    const requested = this.ctx.currentTime;
    const raw = await this.render(this.source, bar, mode);
    if (this.closed) return;
    const buffer = stereoBlock(this.ctx, raw, mode);
    const start = at ?? this.ctx.currentTime + 0.025;
    if (start < this.ctx.currentTime)
      throw new Error("合成未赶上播放进度，请重新试听");
    const voice = this.play(buffer, start);
    const scheduled: Scheduled = {
      bar,
      mode,
      at: start,
      frames: Math.round(buffer.duration * rate),
      cost: this.ctx.currentTime - requested,
    };
    if (at === undefined) this.activate(scheduled);
    else this.pending = scheduled;
    voice.onended = () => {
      if (this.closed) return;
      if (!this.pending) {
        this.fail(new Error("试听缓冲不足，请重新试听"));
        return;
      }
      const next = this.pending;
      this.pending = undefined;
      this.activate(next);
    };
  }

  // Arm only when the previous slot is free: a delayed onended must not
  // allow an early render to overwrite the bar that just started playing.
  private activate(next: Scheduled) {
    const { bar, mode, at, frames, cost } = next;
    const recent = Math.max(cost, this.current?.cost ?? 0);
    this.current = next;
    this.update({ bar, mode });
    if (this.closed) return;
    const duration = frames / rate;
    const end = at + duration;
    // Alternate dense and sparse bars without permanently paying for one
    // slow request. Keep the usual 450 ms window on fast hosts.
    const ahead = Math.min(duration * 0.75, Math.max(0.45, 2 * recent + 0.2));
    this.timer = setTimeout(
      () => {
        if (!this.closed)
          void this.enqueue(this.repeatBar ? bar : bar + 1, end).catch((e) =>
            this.fail(e),
          );
      },
      Math.max(0, (end - this.ctx.currentTime - ahead) * 1000),
    );
  }

  private scheduled(now: number) {
    return this.pending && this.pending.at <= now ? this.pending : this.current;
  }

  cursor() {
    if (this.closed) return;
    const now = this.ctx.currentTime;
    const active = this.scheduled(now);
    if (!active) return;
    const fraction = ((now - active.at) * rate) / active.frames;
    if (fraction >= 0 && fraction < 1) return { bar: active.bar, fraction };
  }

  async pickup(name = "pickup") {
    const now = this.ctx.currentTime;
    if (
      this.closed ||
      !this.current ||
      this.cueBusy ||
      (this.repeatBar && name !== "pickup") ||
      now - this.lastCue < 0.16
    )
      return;
    this.lastCue = now;
    this.cueBusy = true;
    const { bar, at, frames } = this.scheduled(now)!;
    try {
      if (name === "pickup") {
        const raw = await this.render(this.source, bar, "pickup");
        if (!this.closed) this.play(stereoBlock(this.ctx, raw, "pickup"), 0);
        return;
      }
      if (!this.event) throw new Error("当前宿主不支持交互音效");
      const offset = Math.max(0, Math.floor((now - at) * rate));
      const raw = await this.event(this.source, bar, offset, name);
      if (this.closed) return;
      if (!(raw instanceof ArrayBuffer) || raw.byteLength !== 4 + 28800 * 4)
        throw new Error("事件试听数据格式错误");
      const wait = new DataView(raw).getUint32(0, true);
      if (offset >= frames || wait > frames - offset)
        throw new Error("事件起音超出当前小节");
      const buffer = stereoBlock(this.ctx, raw.slice(4), "pickup");
      const start = at + (offset + wait) / rate;
      if (wait && start < this.ctx.currentTime)
        throw new Error("事件合成已错过指定拍点，请重新试听");
      this.play(buffer, wait ? start : Math.max(at, this.ctx.currentTime));
    } catch (reason) {
      this.fail(reason);
    } finally {
      this.cueBusy = false;
    }
  }
}
