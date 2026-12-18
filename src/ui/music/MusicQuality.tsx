import { useState } from "react";
import { errorMessage } from "../notification-state";
import {
  db,
  readQuality,
  readTakeQuality,
  type Report,
  type TakeReport,
} from "./quality-report";
import { busNames, timing } from "./performance-controls";
import { cueStudies, bindingStudies, transitionStudy } from "./quality-study";
import { StudyPlayback, type StudyPlayer } from "./StudyPlayback";

function Levels({ label, data }: { label: string; data: Report["explore"] }) {
  return (
    <details>
      <summary>
        {label} ·{" "}
        {data.frames < 19200
          ? "不足 400 ms"
          : data.lufs === null
            ? "低于响度门限"
            : data.lufs.toFixed(1) + " LUFS"}{" "}
        · 峰值 {db(Math.max(data.left.peak, data.right.peak))} dBFS
      </summary>
      <div>
        最大接缝差 {data.boundaryDelta.toFixed(5)}
        {data.boundaryDelta > 0 && `（进入第 ${data.boundaryBar} 小节）`}
        {data.loopDelta !== null && ` · 循环差 ${data.loopDelta.toFixed(5)}`} ·
        最长近静音 {data.quietMs} ms
      </div>
      {[data.left, data.right].map((s, i) => (
        <div key={i}>
          {i === 0 ? "左" : "右"} · 峰值 {db(s.peak)} · RMS {db(s.rms)} · 低 /
          中 / 高 {s.bandRms.map(db).join(" / ")} dBFS · 直流 {s.dc.toFixed(5)}{" "}
          · 满幅 {s.clipped} 帧
        </div>
      ))}
    </details>
  );
}

function GroupLevels({ mix }: { mix: Report["mix"] }) {
  if (!mix) return null;
  return (
    <details>
      <summary>
        分组峰值 · 配乐最大避让 {(mix.maxDuck * 100).toFixed(1)}%
      </summary>
      <div>
        配乐 {db(mix.music)} · 环境声 {db(mix.ambience)} · 音效{" "}
        {db(mix.effects)} dBFS
      </div>
      <small>
        分组推子和避让之后、总输出限幅之前。结束时避让{" "}
        {(mix.currentDuck * 100).toFixed(1)}%。
      </small>
    </details>
  );
}

function Results({
  result,
  study,
}: {
  result: Report | TakeReport;
  study?: StudyPlayer;
}) {
  if ("replay" in result) {
    return (
      <>
        <div>
          {(result.replay.frames / result.rate).toFixed(2)} 秒 · {result.beats}{" "}
          拍 · {result.events} 个操作 · {result.changes} 次状态切换
        </div>
        <Levels label="记录内的实际混音" data={result.replay} />
        <GroupLevels mix={result.mix} />
      </>
    );
  }
  return (
    <>
      <Levels label="探索" data={result.explore} />
      <Levels label="紧张" data={result.tension} />
      <Levels label="探索 → 紧张 → 探索（含拾取）" data={result.live} />
      <GroupLevels mix={result.mix} />
      {study?.enabled && (
        <small>
          复听从第 1 小节按质检输入重放完整混音，不跟随当前试听位置。
          {study.capture &&
            "播完可另建含本版乐谱和测试输入的记录草稿，非游戏实录。"}
        </small>
      )}
      <StudyPlayback player={study} choices={[transitionStudy(result)]} />
      {result.bindings.length > 0 && (
        <details>
          <summary>游戏绑定 · {result.bindings.length} 项</summary>
          <small>
            第 2 小节前 100 ms 分别发送 0 和 1，比较到该小节开始后 600 ms
            的混音差。切换从相反状态开始。
          </small>
          {result.bindings.map((row) => (
            <div key={row.signal}>
              <strong>{row.signal}</strong>
              {row.section &&
                " · " +
                  row.section +
                  "（谱内第 " +
                  (row.scoreBar + 1) +
                  " 小节）"}
              {row.state &&
                " · 第 " +
                  row.boundaryFrame +
                  " 帧进入" +
                  (row.state === "tension" ? "紧张" : "探索")}
              {row.intensity &&
                " · " +
                  (row.target ? busNames[row.target] : "附加轨强度") +
                  " " +
                  row.intensity.join(" → ") +
                  "%"}
              {row.target === "effects" && !row.cue && " · 用拾取音对照"}
              {row.cue &&
                row.attackFrame !== null &&
                " · " +
                  row.cue +
                  " 等待 " +
                  (row.attackFrame - row.requestFrame) +
                  " 帧"}
              <br />
              两端混音差峰值 {row.deltaPeak.map(db).join(" / ")} dBFS
              <StudyPlayback player={study} choices={bindingStudies(row)} />
            </div>
          ))}
        </details>
      )}
      <details>
        <summary>交互音效 · {result.cues.length} 项</summary>
        <small>
          紧张编曲第 1 小节第 3
          拍过半时分别触发。比较有无事件的混音差，不含设备延迟。
        </small>
        {result.cues.map((cue) => (
          <div key={cue.event}>
            <strong>{cue.event}</strong> · {timing[cue.grid]} · 等待{" "}
            {cue.attackFrame - cue.requestFrame} 帧 ·
            {cue.responseFrame === null
              ? " 未检测到明显变化"
              : ` 起音后第 ${cue.responseFrame - cue.attackFrame} 帧检出变化（请求后 ${((cue.responseFrame - cue.requestFrame) / 48).toFixed(2)} ms）`}
            <br />
            起音后 100 ms · 差值 / 伴奏 RMS {db(cue.deltaRms)} /{" "}
            {db(cue.backingRms)} dBFS · 600 ms 差值峰值 {db(cue.deltaPeak)} dBFS
            {cue.effectsPeak != null && cue.effectsRms != null && (
              <>
                <br />
                音效组
                {cue.effectsResponseFrame == null
                  ? "未检出明显起音"
                  : "起音后第 " +
                    (cue.effectsResponseFrame - cue.attackFrame) +
                    " 帧检出信号"}
                {" · "}头 100 ms RMS {db(cue.effectsRms)} · 峰值{" "}
                {db(cue.effectsPeak)} dBFS（不含配乐避让）
              </>
            )}
            <StudyPlayback player={study} choices={cueStudies(cue)} />
          </div>
        ))}
      </details>
    </>
  );
}

// Parent remounts on source changes, including switching to a saved revision.
export function MusicQuality({
  source,
  check,
  replay = false,
  study,
}: {
  source: string;
  check: (text: string, replay: boolean) => Promise<unknown>;
  replay?: boolean;
  study?: StudyPlayer;
}) {
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<Report | TakeReport>();
  const [failure, setFailure] = useState("");
  async function inspect() {
    study?.reset();
    setPending(true);
    setFailure("");
    setResult(undefined);
    try {
      const report = await check(source, replay);
      setResult(
        replay ? readTakeQuality(report, source) : readQuality(report, source),
      );
    } catch (error) {
      setFailure(errorMessage(error));
    } finally {
      setPending(false);
    }
  }
  return (
    <div className="music-quality">
      <div className="music-line">
        <button disabled={pending} onClick={() => void inspect()}>
          {pending ? "检查中…" : result ? "重新质检" : "本地质检"}
        </button>
        <span role="status">
          {pending
            ? replay
              ? "正在按记录逐帧重放并检查…"
              : "正在检查全曲、切换和音效…"
            : result
              ? result.warnings.length
                ? `${result.warnings.length} 处建议复听`
                : "未触发信号告警，听感请另行试听"
              : replay
                ? "检查记录内的混音与未起音事件，不保存音频"
                : "检查全曲、循环、切换和音效，不保存音频"}
        </span>
      </div>
      {failure && <div role="alert">{failure}</div>}
      {result && (
        <>
          {result.warnings.length > 0 && (
            <ul>
              {result.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          )}
          <Results result={result} study={study} />
        </>
      )}
    </div>
  );
}
