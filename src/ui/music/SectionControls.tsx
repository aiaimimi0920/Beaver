import { useState } from "react";
import { errorMessage } from "../notification-state";
import {
  describeSpan,
  editSection,
  sectionPanel,
  sectionPlan,
  type SectionChange,
  type SectionPanel,
} from "./section-edits";
import { useDraftEdit } from "./use-draft-edit";

type Props = {
  source: string;
  bar: number;
  locate: (bar: number) => void;
  change?: (source: string) => void;
};
const operations = {
  renameSection: "改名",
  splitSection: "拆分",
  resizeSections: "调整分界",
  mergeSections: "合并下一段",
};

export function SectionControls({ source, bar, locate, change }: Props) {
  const panel = sectionPanel(source);
  if (!panel || (!change && panel.first)) return null;
  const index = panel.sections.findIndex(
    (s) => s.first <= bar + 1 && bar + 1 <= s.last,
  );
  if (index < 0) return null;
  const current = panel.sections[index]!;
  return (
    <details className="music-studio">
      <summary>
        乐段设计 · {describeSpan(current)} · {panel.sections.length}/16
      </summary>
      <div className="music-line">
        {panel.sections.map((s, i) => (
          <button
            key={s.name}
            aria-pressed={i === index}
            onClick={() => locate(s.first - 1)}
          >
            {describeSpan(s)}
          </button>
        ))}
      </div>
      <small>
        点乐段定位到段首，再从该小节试听。
        {panel.first ? "首次应用会建立全曲 main 并按选择编辑。" : ""}
      </small>
      {change &&
        typeof window !== "undefined" &&
        window.beaver?.music?.edit && (
          <SectionForm
            key={JSON.stringify([source, index])}
            panel={panel}
            source={source}
            index={index}
            change={change}
          />
        )}
    </details>
  );
}

function SectionForm({
  panel,
  source,
  index,
  change,
}: {
  panel: SectionPanel;
  source: string;
  index: number;
  change: (text: string) => void;
}) {
  const [kind, choose] = useState<SectionChange["kind"]>("renameSection");
  const [name, setName] = useState("");
  const [boundary, setBoundary] = useState<number>();
  const [confirmed, allow] = useState(false);
  const { busy, submit, failure } = useDraftEdit();
  const left = panel.sections[index]!,
    right = panel.sections[index + 1];
  const divide = kind === "splitSection",
    resize = kind === "resizeSections";
  const rightStart =
    boundary ??
    (divide
      ? left.first + Math.floor(left.bars / 2)
      : (right?.first ?? left.last + 1));
  const firstBars = rightStart - left.first;
  const op: SectionChange =
    kind === "renameSection"
      ? { kind, from: left.name, to: name }
      : kind === "splitSection"
        ? { kind, name: left.name, newName: name, firstBars }
        : kind === "resizeSections"
          ? { kind, left: left.name, right: right!.name, firstBars }
          : { kind, left: left.name, right: right!.name };
  let plan,
    reason = "";
  try {
    plan = sectionPlan(panel, op);
  } catch (e) {
    reason = errorMessage(e);
  }
  const canResize = right && right.bars + left.bars > 2;
  const limit = divide ? left.last : (right?.last ?? left.last);
  return (
    <>
      <div className="music-line">
        <label>
          乐段操作
          <select
            disabled={busy}
            value={kind}
            onChange={(e) => {
              choose(e.target.value as SectionChange["kind"]);
              setBoundary(undefined);
              setName("");
              allow(false);
            }}
          >
            <option value="renameSection">{operations.renameSection}</option>
            <option
              value="splitSection"
              disabled={left.bars === 1 || panel.sections.length >= 16}
            >
              {operations.splitSection}
            </option>
            <option value="resizeSections" disabled={!canResize}>
              {operations.resizeSections}
            </option>
            <option value="mergeSections" disabled={!right}>
              {operations.mergeSections}
            </option>
          </select>
        </label>
        {(divide || kind === "renameSection") && (
          <label>
            {divide ? "右段名称" : "新段名"}
            <input
              value={name}
              disabled={busy}
              maxLength={24}
              onChange={(e) => {
                setName(e.target.value);
                allow(false);
              }}
            />
          </label>
        )}
        {(divide || resize) && (
          <label>
            右段起点
            <select
              value={rightStart}
              disabled={busy}
              onChange={(e) => {
                setBoundary(Number(e.target.value));
                allow(false);
              }}
            >
              {Array.from(
                { length: limit - left.first },
                (_, i) => left.first + i + 1,
              ).map((n) => (
                <option key={n} value={n}>
                  第 {n} 小节
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {plan ? (
        <div className="music-quality">
          <span>调整后：{plan.layout.map(describeSpan).join(" → ")}</span>
          {plan.references.map((line) => (
            <span key={line}>{line}</span>
          ))}
          {plan.needsConsent && (
            <label>
              <input
                type="checkbox"
                checked={confirmed}
                disabled={busy}
                onChange={(e) => allow(e.target.checked)}
              />{" "}
              确认上述轨道范围或跳段位置变化
            </label>
          )}
        </div>
      ) : (
        <small>{reason}</small>
      )}
      <div className="music-line">
        <button
          disabled={busy || !plan || (plan.needsConsent && !confirmed)}
          onClick={() =>
            void submit(
              () =>
                editSection(source, op, confirmed, window.beaver.music!.edit),
              change,
            )
          }
        >
          应用乐段到草稿
        </button>
        <small>
          不移动小节，不复制轨道。只更新谱内引用；若游戏按段名响应，请核对脚本。
        </small>
      </div>
      {failure && <div role="alert">{failure}</div>}
    </>
  );
}
