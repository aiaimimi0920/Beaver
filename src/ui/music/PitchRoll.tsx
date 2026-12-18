import {
  Fragment,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import type { Audition } from "./audition";
import type { Melody } from "./melody-grid";
import { pitchName, sounding, type Difference } from "./melody-pitch";

type Props = {
  score: Melody;
  bar: number;
  selected: number;
  diff?: Difference;
  choose?: (step: number, degree: number) => void;
  cursor?: () => ReturnType<Audition["cursor"]>;
};

const steps = Array.from({ length: 16 }, (_, i) => i);
const degrees = Array.from({ length: 15 }, (_, i) => 14 - i);

function Playhead({
  bar,
  score,
  cursor,
}: Pick<Props, "bar" | "score" | "cursor">) {
  const head = useRef<HTMLDivElement>(null);
  const bars = score.bars.length;
  useEffect(() => {
    const node = head.current;
    if (!node || !cursor) return;
    let frame: number;
    const draw = () => {
      const current = cursor();
      node.hidden = !current || current.bar % bars !== bar;
      if (current && !node.hidden)
        node.style.transform = "translateX(" + current.fraction * 100 + "%)";
      frame = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(frame);
  }, [bar, bars, cursor]);
  return (
    <div hidden ref={head} className="pitch-playhead" aria-hidden="true" />
  );
}

export function PitchRoll({
  score,
  bar,
  selected,
  diff,
  choose,
  cursor,
}: Props) {
  const { root, melody } = score.bars[bar]!;
  const [focus, setFocus] = useState(7 * 16);
  const container = useRef<HTMLDivElement>(null);
  const occupied = steps.map((step) => sounding(melody, step));

  function navigate(
    event: KeyboardEvent<HTMLButtonElement>,
    row: number,
    column: number,
  ) {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    switch (event.key) {
      case "ArrowUp":
        row--;
        break;
      case "ArrowDown":
        row++;
        break;
      case "ArrowLeft":
        column--;
        break;
      case "ArrowRight":
        column++;
        break;
      case "Home":
        column = 0;
        break;
      case "End":
        column = 15;
        break;
      default:
        return;
    }
    event.preventDefault();
    if (column < 0 || column > 15 || row < 0 || row > 14) return;
    container.current?.querySelectorAll("button")[row * 16 + column]?.focus();
  }
  return (
    <div
      className="pitch-scroll"
      role="group"
      aria-label={"第 " + (bar + 1) + " 小节旋律"}
      ref={container}
    >
      <div className="pitch-roll">
        <span>音高</span>
        {steps.map((i) => (
          <span key={i} data-delta={diff?.steps.includes(i) || undefined}>
            {i + 1}
          </span>
        ))}
        {degrees.map((degree, row) => {
          const pitch = pitchName(score, degree);
          const inChord = [0, 2, 4].includes((degree + 7 - root) % 7);
          return (
            <Fragment key={degree}>
              <span data-tone={inChord || undefined}>{pitch}</span>
              {steps.map((step) => {
                const index = occupied[step]!;
                const note = melody[index];
                const hit = note?.[1] === degree;
                const label =
                  "第 " +
                  (step + 1) +
                  " 格 · " +
                  pitch +
                  (hit
                    ? " · 起于第 " +
                      (note[0] + 1) +
                      " 格，持续 " +
                      note[2] +
                      " 格"
                    : note
                      ? " · 改变整音音高"
                      : " · 写入 1 格");
                return (
                  <button
                    type="button"
                    key={step}
                    title={choose || hit ? label : undefined}
                    aria-label={choose || hit ? label : pitch}
                    disabled={!choose}
                    tabIndex={focus === row * 16 + step ? 0 : -1}
                    onFocus={() => setFocus(row * 16 + step)}
                    onKeyDown={(e) => navigate(e, row, step)}
                    onClick={() => choose?.(step, degree)}
                    data-beat={step % 4 === 0 || undefined}
                    data-tone={inChord || undefined}
                    data-note={
                      hit ? (note[0] === step ? "attack" : "hold") : undefined
                    }
                    data-tail={
                      (hit && note[0] + note[2] === step + 1) || undefined
                    }
                    aria-pressed={hit && selected === index}
                  />
                );
              })}
            </Fragment>
          );
        })}
        {cursor && <Playhead cursor={cursor} bar={bar} score={score} />}
      </div>
    </div>
  );
}
