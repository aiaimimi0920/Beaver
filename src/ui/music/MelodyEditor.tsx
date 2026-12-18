import { useState } from "react";
import { errorMessage } from "../notification-state";
import type { Audition } from "./audition";
import { editMelody, type Melody, type Edit, type Note } from "./melody-grid";
import {
  keyName,
  pitchName,
  sounding,
  triad,
  type Difference,
} from "./melody-pitch";
import { PitchRoll } from "./PitchRoll";

type Props = {
  score: Melody;
  source: string;
  bar: number;
  change?: (next: string) => void;
  cursor?: () => ReturnType<Audition["cursor"]>;
  diff?: Difference;
};

function options(first: number, last: number, label: (n: number) => string) {
  return Array.from({ length: last - first + 1 }, (_, i) => {
    const n = first + i;
    return (
      <option key={n} value={n}>
        {label(n)}
      </option>
    );
  });
}

function BarControls({ score, bar, source, change, diff, cursor }: Props) {
  const [picked, pick] = useState(0);
  const [error, fail] = useState("");
  const [last, remember] = useState<{ before: string; after: string }>();
  const { root, melody } = score.bars[bar]!;
  const selected = Math.min(picked, melody.length - 1);
  const note = melody[selected];
  const previous = melody[selected - 1];
  const first = previous ? previous[0] + previous[2] : 0;
  const end = melody[selected + 1]?.[0] ?? 16;
  const undo = last?.after === source;

  function apply(edit: Edit) {
    if (!change) return;
    try {
      const after = editMelody(source, bar, edit);
      if (after === source) return;
      remember({ before: source, after });
      if ("add" in edit) pick(melody.filter(([at]) => at < edit.add[0]).length);
      change(after);
      fail("");
    } catch (reason) {
      fail(errorMessage(reason));
    }
  }
  function update(replace: Note | null) {
    apply({ index: selected, replace });
  }
  function choose(step: number, degree: number) {
    const index = sounding(melody, step);
    const current = melody[index];
    if (!current) return apply({ add: [step, degree, 1] });
    pick(index);
    fail("");
    if (degree !== current[1])
      apply({ index, replace: [current[0], degree, current[2]] });
  }
  return (
    <div className="melody-editor">
      <div className="music-line">
        <label>
          和弦
          <select
            aria-label="本小节和弦"
            value={root}
            disabled={!change}
            onChange={(e) => apply({ root: Number(e.target.value) })}
          >
            {options(0, 6, (n) => {
              const { symbol, tones } = triad(score, n);
              return symbol + " · " + tones.join(" ");
            })}
          </select>
        </label>
        <span>调式 · {keyName(score)}</span>
        {change && last && (undo || last.before === source) && (
          <button
            type="button"
            onClick={() => {
              fail("");
              change(undo ? last.before : last.after);
            }}
          >
            {undo ? "撤销上次改动" : "重做上次改动"}
          </button>
        )}
      </div>
      {change && (
        <div className="music-line">
          {note ? (
            <>
              <label>
                起始格
                <select
                  aria-label="起始格"
                  value={note[0]}
                  onChange={(e) =>
                    update([Number(e.target.value), note[1], note[2]])
                  }
                >
                  {options(first, end - note[2], (n) => String(n + 1))}
                </select>
              </label>
              <label>
                音高
                <select
                  aria-label="音高"
                  value={note[1]}
                  onChange={(e) =>
                    update([note[0], Number(e.target.value), note[2]])
                  }
                >
                  {options(0, 14, (n) => pitchName(score, n))}
                </select>
              </label>
              <label>
                时值
                <select
                  aria-label="持续格数"
                  value={note[2]}
                  onChange={(e) =>
                    update([note[0], note[1], Number(e.target.value)])
                  }
                >
                  {options(1, end - note[0], (n) => n + " 格")}
                </select>
              </label>
              <button type="button" onClick={() => update(null)}>
                删除选中音符
              </button>
            </>
          ) : (
            <span>本小节休止。点格子写入第一个音符。</span>
          )}
        </div>
      )}
      {error && <div role="alert">{error}</div>}
      {diff?.changed && (
        <div className="pitch-delta">
          {diff.chord && "和弦 " + diff.chord + "　"}
          {diff.steps.length > 0 &&
            "旋律变化 · 第 " + diff.steps.map((i) => i + 1).join("、") + " 格"}
        </div>
      )}
      <PitchRoll
        score={score}
        bar={bar}
        diff={diff}
        cursor={cursor}
        selected={change ? selected : -1}
        choose={change ? choose : undefined}
      />
      <small>
        蓝色行是和弦音。每拍 4 格，界面从 1 起算，源码从 0 起算。
        {change
          ? "空列写入 1 格音，点音块选中，点同列其他音高移动整音。方向键移动，回车确认。"
          : "当前版本只读。"}
      </small>
    </div>
  );
}

export function MelodyEditor(props: Props) {
  const [open, setOpen] = useState(false);
  const { score, bar } = props;
  const { root, melody } = score.bars[bar]!;
  return (
    <details
      className="music-studio"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>
        旋律与和弦 · 第 {bar + 1} 小节 · {triad(score, root).symbol} ·{" "}
        {melody.length} 个音
      </summary>
      {open && <BarControls key={bar} {...props} />}
    </details>
  );
}
