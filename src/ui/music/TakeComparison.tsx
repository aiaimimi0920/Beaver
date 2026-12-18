import { useEffect, useRef, useState, type ReactNode } from "react";
import { errorMessage } from "../notification-state";
import { MusicQuality } from "./MusicQuality";
import { compareTake } from "./take-comparison";

type Props = {
  source: string;
  takes: Record<string, string>;
  input?: string | File;
  select: (input?: string | File) => void;
  capture: (record: string) => void;
  children: (record: string) => ReactNode;
};
type Request = { source: string; input: File | string };
type Pair = Awaited<ReturnType<typeof compareTake>>;

export function TakeComparison({
  source,
  takes,
  input,
  select,
  capture,
  children,
}: Props) {
  const [request, setRequest] = useState<Request>();
  const picker = useRef<HTMLInputElement>(null);
  const path = typeof input === "string" ? input : "";
  const raw = typeof input === "string" ? takes[input] : input;
  const paths = Object.keys(takes).sort();
  useEffect(() => setRequest(undefined), [source, input, raw]);
  return (
    <div className="music-preview" role="group" aria-label="对照重放">
      <small>
        用同一组游戏输入比较原谱和当前乐谱。保留操作顺序、输入帧和总时长，不按新速度拉伸。
        变更速度或绑定可能改变起音和换段。切换版本后从头重放。
      </small>
      <div className="music-line task-music-compare">
        {paths.length > 0 && (
          <select
            aria-label="选择已打开的演奏记录"
            value={path}
            onChange={(e) => select(e.target.value || undefined)}
          >
            <option value="">选择本机文件…</option>
            {paths.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        )}
        {path ? (
          <small>使用资料页中的版本，含未保存的编辑。</small>
        ) : (
          <>
            <button type="button" onClick={() => picker.current?.click()}>
              选择 .btake 文件
            </button>
            <input
              ref={picker}
              hidden
              type="file"
              accept=".btake"
              aria-label="选择对照演奏记录"
              onChange={(e) => {
                select(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
          </>
        )}
        {input && typeof input !== "string" && (
          <span style={{ overflowWrap: "anywhere" }}>{input.name}</span>
        )}
        <button
          disabled={raw === undefined}
          onClick={() =>
            raw !== undefined && setRequest({ source, input: raw })
          }
        >
          核对两版
        </button>
      </div>
      {request && request.source === source && request.input === raw && (
        <Comparison request={request} capture={capture}>
          {children}
        </Comparison>
      )}
    </div>
  );
}

function Comparison({
  request,
  capture,
  children,
}: Pick<Props, "capture" | "children"> & { request: Request }) {
  const [checked, setChecked] = useState<{
    request: Request;
    pair?: Pair;
    error?: string;
  }>();
  const [original, chooseOriginal] = useState(false);
  const music = window.beaver.music!;
  useEffect(() => {
    let active = true;
    chooseOriginal(false);
    void compareTake(request.input, request.source, music).then(
      (pair) => {
        if (active) setChecked({ request, pair });
      },
      (reason: unknown) => {
        if (active) setChecked({ request, error: errorMessage(reason) });
      },
    );
    return () => {
      active = false;
    };
  }, [request, music]);
  if (checked?.request !== request)
    return <span role="status">正在核对原记录和新乐谱的输入兼容性…</span>;
  const pair = checked.pair;
  if (!pair) return <div role="alert">{checked.error}</div>;
  if (pair.identical)
    return <div role="status">两份乐谱完全相同。修改当前乐谱后再对照。</div>;
  return (
    <>
      <div className="music-line">
        <button aria-pressed={original} onClick={() => chooseOriginal(true)}>
          原演奏 · {pair.oldBpm} BPM
        </button>
        <button aria-pressed={!original} onClick={() => chooseOriginal(false)}>
          当前乐谱 · {pair.newBpm} BPM
        </button>
        <span role="status">
          {original ? "原演奏" : "对照版"} · {pair.seconds.toFixed(2)} 秒 ·{" "}
          {pair.events} 个输入
        </span>
      </div>
      {children(original ? pair.original : pair.derived)}
      <div>
        {(
          [
            ["原演奏", pair.original],
            ["对照版", pair.derived],
          ] as const
        ).map(([label, record]) => (
          <div
            className="music-line"
            key={label}
            role="group"
            aria-label={label + "质检"}
          >
            <strong>{label}</strong>
            <MusicQuality source={record} check={music.check} replay />
          </div>
        ))}
      </div>
      <div className="music-line">
        <button disabled={original} onClick={() => capture(pair.derived)}>
          另建对照记录草稿
        </button>
        <small>
          对照版不是新的游戏实录。另存后可独立重放，不覆盖原记录或当前乐谱。
        </small>
      </div>
    </>
  );
}
