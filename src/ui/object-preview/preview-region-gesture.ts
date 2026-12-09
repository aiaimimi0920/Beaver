import {
  normalizedRegion,
  type ImageRegion,
} from "../../shared/object-rework-image";

type Point = { x: number; y: number };
type Paint = (region: ImageRegion | null) => void;
type Schedule = (work: () => void) => () => void;
interface ActiveDrag {
  pointer: number;
  scope: string;
  from: Point;
  pointMode: boolean;
  latest: () => Point | null;
  release: () => void;
}

const nextPaint: Schedule = (work) => {
  const id = requestAnimationFrame(work);
  return () => cancelAnimationFrame(id);
};

export function imagePointer(
  bounds: Pick<DOMRect, "left" | "top" | "width" | "height">,
  clientX: number,
  clientY: number,
): Point | null {
  if (bounds.width <= 0 || bounds.height <= 0) return null;
  const x = (clientX - bounds.left) / bounds.width;
  const y = (clientY - bounds.top) / bounds.height;
  return Number.isFinite(x) && Number.isFinite(y) ? { x, y } : null;
}

/** Draw one provisional SVG rectangle without updating the React selection. */
export class PreviewRegionGesture {
  private drag?: ActiveDrag;
  private stopPaint?: () => void;

  constructor(
    private readonly paint: Paint,
    private readonly schedule: Schedule = nextPaint,
  ) {}

  begin(
    pointer: number,
    scope: string,
    from: Point,
    pointMode: boolean,
    release: () => void,
  ): boolean {
    if (this.drag) return false;
    this.drag = {
      pointer,
      scope,
      from,
      pointMode,
      latest: () => from,
      release,
    };
    return true;
  }

  move(pointer: number, scope: string, sample: () => Point | null) {
    const drag = this.current(pointer, scope);
    if (!drag || drag.pointMode) return;
    drag.latest = sample;
    if (this.stopPaint) return;
    this.stopPaint = this.schedule(() => {
      if (this.drag !== drag) return;
      this.stopPaint = undefined;
      const to = drag.latest();
      this.paint(to ? normalizedRegion(drag.from, to) : null);
    });
  }

  finish(pointer: number, scope: string, to: Point | null) {
    const drag = this.current(pointer, scope);
    if (!drag) return null;
    this.cancel();
    return to
      ? {
          from: drag.from,
          to,
          pointMode: drag.pointMode,
          region: drag.pointMode ? null : normalizedRegion(drag.from, to),
        }
      : null;
  }

  cancel(pointer?: number, scope?: string): boolean {
    const drag = this.drag;
    if (
      !drag ||
      (pointer !== undefined && drag.pointer !== pointer) ||
      (scope !== undefined && drag.scope !== scope)
    )
      return false;
    this.drag = undefined;
    this.stopPaint?.();
    this.stopPaint = undefined;
    this.paint(null);
    drag.release();
    return true;
  }

  private current(pointer: number, scope: string) {
    const drag = this.drag;
    return drag?.pointer === pointer && drag.scope === scope ? drag : undefined;
  }
}

export function paintDraftRegion(
  element: SVGRectElement | null,
  region: ImageRegion | null,
) {
  if (!element) return;
  if (region) {
    element.setAttribute("x", String(region.x * 1000));
    element.setAttribute("y", String(region.y * 1000));
    element.setAttribute("width", String(region.width * 1000));
    element.setAttribute("height", String(region.height * 1000));
  }
  element.setAttribute("visibility", region ? "visible" : "hidden");
}
