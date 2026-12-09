type FrameClock = {
  request(work: () => void): number;
  cancel(frame: number): void;
};

const browserFrames: FrameClock = {
  request: (work) => requestAnimationFrame(work),
  cancel: (frame) => cancelAnimationFrame(frame),
};

/** A scene change requests one frame; a change during paint can request the next. */
export class ModelPreviewPaint {
  private pending: number | null = null;
  private closed = false;

  constructor(
    private readonly visible: () => boolean,
    private readonly paint: () => void,
    private readonly frames: FrameClock = browserFrames,
  ) {}

  request = () => {
    if (this.closed || this.pending !== null || !this.visible()) return;
    const frame = this.frames.request(() => {
      if (this.pending !== frame) return;
      this.pending = null;
      if (!this.closed && this.visible()) this.paint();
    });
    this.pending = frame;
  };

  cancel = () => {
    const frame = this.pending;
    this.pending = null;
    if (frame !== null) this.frames.cancel(frame);
  };

  close = () => {
    this.closed = true;
    this.cancel();
  };
}

export const modelPreviewPixelRatio = (value: number) =>
  Math.min(value > 0 ? value : 1, 2);

export const modelPreviewDefaultNear = 0.01;

export function modelPreviewNearPlane(boxDiagonal: number) {
  // The initial camera is farther from the center than one diagonal. A
  // half-diagonal near plane keeps tiny scenes inside the view without
  // changing the projection precision of ordinary-sized models.
  const scaled = boxDiagonal * 0.5;
  return scaled > 0 && scaled < modelPreviewDefaultNear
    ? scaled
    : modelPreviewDefaultNear;
}

export function modelPreviewViewport(
  width: number,
  measuredHeight: number,
  fit: boolean,
) {
  if (!(width > 0 && measuredHeight > 0)) return null;
  return { width, height: fit ? measuredHeight : 360 };
}
