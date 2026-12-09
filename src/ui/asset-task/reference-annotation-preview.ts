import type { AssetAnnotation } from "../../shared/asset-task";

type Paint = { mark: AssetAnnotation; width: number; height: number };
type Schedule = (work: () => void) => () => void;

const nextFrame: Schedule = (work) => {
  const id = requestAnimationFrame(work);
  return () => cancelAnimationFrame(id);
};

export class ReferenceAnnotationPreview {
  private next?: Paint;
  private painted?: Paint & { layer: SVGGElement; points: number };
  private cancelPaint?: () => void;
  private generation = 0;

  constructor(
    private readonly getLayer: () => SVGGElement | null,
    private readonly schedule: Schedule = nextFrame,
  ) {}

  draw(mark: AssetAnnotation, width: number, height: number) {
    this.next = { mark, width, height };
    if (this.cancelPaint) return;
    const generation = this.generation;
    this.cancelPaint = this.schedule(() => {
      if (generation !== this.generation) return;
      this.cancelPaint = undefined;
      this.paint();
    });
  }

  clear() {
    this.generation++;
    this.cancelPaint?.();
    this.cancelPaint = undefined;
    this.next = undefined;
    const layer = this.painted?.layer;
    this.painted = undefined;
    layer?.setAttribute("visibility", "hidden");
    layer
      ?.querySelector<SVGPolylineElement>("[data-draft-line]")
      ?.points.clear();
  }

  private paint() {
    const layer = this.getLayer();
    const next = this.next;
    if (!layer || !next) return;
    const { mark, width, height } = next;
    const [a, b] = mark.points;
    const box = layer.querySelector<SVGRectElement>("[data-draft-box]");
    const line = layer.querySelector<SVGPolylineElement>("[data-draft-line]");
    const svg = layer.ownerSVGElement;
    if (!a || !b || !box || !line || !svg) return;
    if (mark.kind === "box") {
      box.setAttribute("x", String(Math.min(a[0], b[0]) * width));
      box.setAttribute("y", String(Math.min(a[1], b[1]) * height));
      box.setAttribute("width", String(Math.abs(a[0] - b[0]) * width));
      box.setAttribute("height", String(Math.abs(a[1] - b[1]) * height));
      box.removeAttribute("display");
      line.setAttribute("display", "none");
    } else {
      const previous = this.painted;
      // A brush only appends to the active transaction. Existing points remain
      // in the SVG list rather than being cloned/formatted for every move.
      const start =
        mark.kind === "brush" &&
        previous?.mark === mark &&
        previous.layer === layer &&
        previous.width === width &&
        previous.height === height
          ? previous.points
          : 0;
      if (start === 0) line.points.clear();
      for (let i = start; i < mark.points.length; i++) {
        const [x, y] = mark.points[i]!;
        const point = svg.createSVGPoint();
        point.x = x * width;
        point.y = y * height;
        line.points.appendItem(point);
      }
      const marker = line.getAttribute("data-arrow-marker");
      if (mark.kind === "arrow" && marker)
        line.setAttribute("marker-end", marker);
      else line.removeAttribute("marker-end");
      line.removeAttribute("display");
      box.setAttribute("display", "none");
    }
    layer.setAttribute("visibility", "visible");
    this.painted = { ...next, layer, points: mark.points.length };
  }
}
