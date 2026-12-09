import {
  AnimationMixer,
  type AnimationAction,
  type AnimationClip,
  type Object3D,
} from "three";

export class ModelPreviewAnimation {
  readonly clips: readonly AnimationClip[];
  private selected = 0;
  private mixer: AnimationMixer | undefined;
  private action: AnimationAction | undefined;
  private lastTime: number | undefined;
  private playing = false;
  private closed = false;

  constructor(
    private readonly model: Object3D,
    clips: readonly AnimationClip[],
  ) {
    this.clips = clips.filter(
      (clip) =>
        Number.isFinite(clip.duration) &&
        clip.duration > 0 &&
        clip.tracks.length > 0,
    );
  }

  select(index: number) {
    if (this.closed || !this.clips[index] || index === this.selected) return;
    const previous = this.clips[this.selected]!;
    this.action?.stop();
    this.mixer?.uncacheAction(previous, this.model);
    this.action = undefined;
    this.playing = false;
    this.resetClock();
    this.selected = index;
  }

  get elapsed() {
    return this.action?.time;
  }

  private actionForClip() {
    const clip = this.clips[this.selected];
    if (!clip) return undefined;
    this.mixer ??= new AnimationMixer(this.model);
    return (this.action ??= this.mixer.clipAction(clip).play());
  }

  seek(seconds: number) {
    const clip = this.clips[this.selected];
    if (
      this.closed ||
      !clip ||
      !Number.isFinite(seconds) ||
      seconds < 0 ||
      seconds > clip.duration
    )
      return false;
    const action = this.actionForClip();
    if (!action) return false;
    this.playing = false;
    this.resetClock();
    // Evaluate without advancing loop state so the authored endpoint is visible.
    action.time = seconds;
    this.mixer?.update(0);
    return true;
  }

  toggle() {
    if (this.closed || (!this.playing && !this.actionForClip())) return false;
    this.playing = !this.playing;
    this.resetClock();
    return this.playing;
  }

  resetClock() {
    this.lastTime = undefined;
  }

  frame(now: number) {
    if (!this.playing) return false;
    const before = this.lastTime;
    this.lastTime = now;
    this.mixer?.update(
      before === undefined
        ? 0
        : Math.min(0.1, Math.max(0, (now - before) / 1000)),
    );
    return true;
  }

  close() {
    this.closed = true;
    this.playing = false;
    this.resetClock();
    this.mixer?.stopAllAction();
    this.mixer?.uncacheRoot(this.model);
    this.action = undefined;
    this.mixer = undefined;
  }
}
