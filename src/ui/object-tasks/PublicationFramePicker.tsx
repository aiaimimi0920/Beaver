import { useEffect, useState, useSyncExternalStore } from "react";
import type { ObjectPublicationFollowup } from "./object-publication-followup";
import {
  parsePublicationFrameChoices,
  referenceKey,
  referenceOf,
  sameFrame,
  type PublicationFrameChoice,
} from "./publication-frame-evidence";
import { PreviewFrameRegions } from "../object-preview/PreviewFrameRegions";

export { parsePublicationFrames } from "./publication-frame-evidence";

type Menu = {
  session: ObjectPublicationFollowup;
  choices: PublicationFrameChoice[];
  error?: string;
};

export function PublicationFramePicker({
  session,
}: {
  session: ObjectPublicationFollowup;
}) {
  const state = useSyncExternalStore(
    session.subscribe,
    session.getSnapshot,
    session.getSnapshot,
  );
  const [menu, setMenu] = useState<Menu>();
  const [revision, setRevision] = useState(0);
  const reference = state.draft.previewFrame;
  const boundRun = reference?.runId;
  const boundId = reference?.frameId;
  const recoveryBlocked = state.recoveryBlocked;
  useEffect(() => {
    if (!recoveryBlocked && boundRun && boundId)
      void session.verifyStoredFrame();
  }, [session, boundRun, boundId, recoveryBlocked]);
  useEffect(() => {
    let active = true;
    void session
      .frameChoices()
      .then((raw) => {
        const choices = parsePublicationFrameChoices(raw, session);
        if (active) setMenu({ session, choices });
      })
      .catch((reason: unknown) => {
        if (active) setMenu({ session, choices: [], error: String(reason) });
      });
    return () => {
      active = false;
    };
  }, [session, revision]);
  const current = menu?.session === session ? menu : undefined;
  const choices = current?.choices ?? [];
  const focused = state.frameRequest ?? reference;
  const verified =
    state.verifiedFrame &&
    reference &&
    sameFrame(referenceOf(state.verifiedFrame), reference)
      ? state.verifiedFrame
      : undefined;
  const locked = state.busy || state.retry || state.recoveryBlocked;
  return (
    <fieldset disabled={locked}>
      <legend>附加此版本的编号预览帧（可选）</legend>
      <p>
        列表只显示同版本最近 8 个编号帧的索引，尚未核验。
        选择后才核验并读取原图，验证失败不会替换已保留的引用。
      </p>
      <button type="button" onClick={() => setRevision((value) => value + 1)}>
        刷新已保存编号帧列表
      </button>
      {current?.error && <p role="alert">{current.error}</p>}
      <select
        aria-label="后续任务编号帧"
        value={focused ? referenceKey(focused) : ""}
        onChange={(event) => {
          const value = event.target.value;
          if (!value) {
            session.clearFrame();
            return;
          }
          const item = choices.find((choice) => referenceKey(choice) === value);
          if (item) {
            void session.selectFrame({
              runId: item.runId,
              frameId: item.frameId,
            });
          } else if (reference && referenceKey(reference) === value) {
            void session.selectFrame(reference);
          }
        }}
      >
        <option value="">不附加图片</option>
        {focused && !choices.some((choice) => sameFrame(choice, focused)) && (
          <option value={referenceKey(focused)}>
            {verified && sameFrame(reference, focused)
              ? "已保留的编号帧（已核验）"
              : "已保留的编号帧引用（待核验）"}
          </option>
        )}
        {choices.map((choice) => (
          <option key={referenceKey(choice)} value={referenceKey(choice)}>
            {choice.savedAt} · {choice.path} · {choice.regionCount} 个区域 ·{" "}
            {verified && sameFrame(reference, choice) ? "已核验" : "待核验"}
          </option>
        ))}
      </select>
      {state.frameRequest && <p role="status">正在核验选定的原始编号帧…</p>}
      {state.frameError && (
        <p role="alert">未替换草稿中的编号帧：{state.frameError.detail}</p>
      )}
      {state.frameError && (
        <button
          type="button"
          onClick={() => {
            if (state.frameError)
              void session.selectFrame(state.frameError.reference);
          }}
        >
          重新核验选定帧
        </button>
      )}
      {(reference || state.frameRequest || state.frameError) && (
        <button type="button" onClick={session.clearFrame}>
          明确不附加图片
        </button>
      )}
      {verified && (
        <PreviewFrameRegions
          key={referenceKey(referenceOf(verified))}
          frame={verified.frame}
          selection={verified.selection}
        />
      )}
      <p>
        附加原帧、相机、编号区域与保存时意见。二维区域不代表三维命中；后续任务仍须人工验收。
      </p>
      <p>
        模型图片传输上限为 1
        MiB；超过上限只返回大小限制与来源信息，请降低预览分辨率重新保存。
      </p>
    </fieldset>
  );
}
