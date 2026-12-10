import {
  useId,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { Dialog } from "../components";
import { call } from "../api";
import { browserDraftStorage } from "./object-import-draft";
import { ObjectGenerationSession } from "./object-generation-session";

export function ObjectGenerateDialog({
  projectId,
  close,
  openObject,
  openManufacture,
}: {
  projectId: string;
  close: () => void;
  openObject: (projectId: string, objectId: string) => void;
  openManufacture: (
    projectId: string,
    objectId: string,
    taskId: string,
  ) => void;
}) {
  const [session] = useState(
    () => new ObjectGenerationSession(projectId, call, browserDraftStorage),
  );
  const nameField = useRef<HTMLInputElement>(null);
  const [discarding, setDiscarding] = useState(false);
  const explanationId = useId();
  const stayButton = useRef<HTMLButtonElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const { saved, busy, error, recovery, unsavedEdits } = useSyncExternalStore(
    session.subscribe,
    session.getSnapshot,
    session.getSnapshot,
  );
  const { fields, pending, receipt } = saved;
  const locked = busy || Boolean(pending) || Boolean(receipt);
  const confirmDiscard = discarding && unsavedEdits;
  useLayoutEffect(() => {
    if (confirmDiscard) {
      stayButton.current?.focus();
      return;
    }
    const previous = returnFocus.current;
    returnFocus.current = null;
    if (previous)
      (previous.isConnected ? previous : closeButton.current)?.focus();
    if (discarding) setDiscarding(false);
  }, [confirmDiscard, discarding]);
  const requestClose = () => {
    if (!session.getSnapshot().unsavedEdits) {
      close();
    } else if (discarding) {
      setDiscarding(false);
    } else {
      const focused = document.activeElement;
      returnFocus.current =
        focused instanceof HTMLElement &&
        focused.closest(".op-object-generate-dialog")
          ? focused
          : closeButton.current;
      setDiscarding(true);
    }
  };
  return (
    <Dialog
      title="生成对象"
      close={requestClose}
      className="op-object-generate-dialog"
    >
      <p className="op-muted">
        确认后创建新对象及待调度制作任务；不会立即调用模型或生成文件。草稿按目标项目保存。
      </p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (!session.getSnapshot().unsavedEdits) void session.submit();
        }}
      >
        <fieldset disabled={locked}>
          <div className="op-object-form-row">
            <label className="op-field">
              对象名称（选填）
              <input
                ref={nameField}
                maxLength={256}
                value={fields.name}
                onChange={(event) => session.edit({ name: event.target.value })}
              />
            </label>
            <label className="op-field">
              生成内容
              <select
                value={fields.category}
                onChange={(event) =>
                  session.edit({ category: event.target.value })
                }
              >
                {["图像", "音频", "模型", "场景", "翻译", "脚本", "其他"].map(
                  (value) => (
                    <option key={value}>{value}</option>
                  ),
                )}
              </select>
            </label>
          </div>
          <label className="op-field">
            任务描述
            <textarea
              rows={4}
              required
              maxLength={20000}
              value={fields.prompt}
              onChange={(event) => session.edit({ prompt: event.target.value })}
            />
          </label>
          <label className="op-field">
            验收要求（选填）
            <textarea
              rows={2}
              maxLength={10000}
              value={fields.acceptance}
              onChange={(event) =>
                session.edit({ acceptance: event.target.value })
              }
            />
          </label>
        </fieldset>
        {pending && !receipt && (
          <section aria-label="旧生成请求">
            <p>
              请求：{saved.id}
              。重试仍使用同一请求；如计划已更新，可先核对旧请求。
            </p>
            <button
              type="button"
              disabled={busy}
              onClick={() => void session.reconcile()}
            >
              核对旧请求
            </button>
            {recovery.kind === "checking" && (
              <p role="status">正在核对旧请求…</p>
            )}
            {"note" in recovery && <p role="status">{recovery.note}</p>}
            {recovery.kind === "copy" && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  void session.editableCopy().then((copied) => {
                    if (copied)
                      requestAnimationFrame(() => nameField.current?.focus());
                  });
                }}
              >
                复制为可编辑草稿
              </button>
            )}
          </section>
        )}
        {error && <p role="alert">{error}</p>}
        {unsavedEdits && (
          <p role="status">
            本窗口的新输入仍在编辑框中。可重试仅保存草稿；如果另一窗口已更新，请先手动复制本窗口输入。不会覆盖另一窗口的草稿。
          </p>
        )}
        {receipt && (
          <p role="status">
            对象和制作任务已创建，尚未生成或验收。请在项目任务面板中查看和调度。
          </p>
        )}
        {confirmDiscard ? (
          <section aria-label="关闭未保存草稿">
            <p id={explanationId}>
              关闭会丢失本窗口未保存的新输入。要继续编辑还是放弃？
            </p>
            <footer>
              <button
                ref={stayButton}
                type="button"
                aria-describedby={explanationId}
                onClick={() => setDiscarding(false)}
              >
                继续编辑
              </button>
              <button className="danger" type="button" onClick={close}>
                放弃未保存输入并关闭
              </button>
            </footer>
          </section>
        ) : (
          <footer>
            <button type="button" ref={closeButton} onClick={requestClose}>
              {unsavedEdits ? "关闭窗口" : "关闭并保留草稿"}
            </button>
            {unsavedEdits && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  if (session.retryDraftSave()) closeButton.current?.focus();
                }}
              >
                重试仅保存草稿
              </button>
            )}
            {receipt ? (
              <>
                <button type="button" onClick={() => session.newDraft()}>
                  创建另一个对象
                </button>
                <button
                  type="button"
                  className="primary"
                  onClick={() => {
                    const run = receipt.runs[0];
                    if (run)
                      openManufacture(
                        projectId,
                        run.objectId,
                        run.mediumTaskId,
                      );
                  }}
                >
                  前往制造任务
                </button>
                <button
                  type="button"
                  onClick={() => {
                    const id = receipt.objectIds[0];
                    if (id) openObject(projectId, id);
                  }}
                >
                  打开对象
                </button>
              </>
            ) : (
              <button
                type="submit"
                className="primary"
                disabled={busy || unsavedEdits || !fields.prompt.trim()}
              >
                {busy
                  ? "正在确认…"
                  : pending
                    ? "按原请求重试"
                    : "确认创建对象和任务"}
              </button>
            )}
          </footer>
        )}
      </form>
    </Dialog>
  );
}
