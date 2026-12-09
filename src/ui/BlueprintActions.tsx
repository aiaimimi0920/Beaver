import { useState } from "react";
import type { Project } from "../shared/types";
import { call, type Run } from "./api";
import type { BlueprintDraftControls } from "./blueprint-draft-workspace";
import { Dialog } from "./components";

export function BlueprintActions({
  editor,
  run,
}: {
  editor: BlueprintDraftControls;
  run: Run;
}) {
  const [discard, setDiscard] = useState(false);
  const { saving, hasDraft, saved, stale, problems } = editor;
  return (
    <>
      <div className="blueprint-toolbar">
        <span className="prototype-label">交互原型 · 仅保存规划</span>
        <span className="muted" role="status">
          {saving
            ? "正在保存提交时的规划 · 可继续编辑"
            : hasDraft
              ? "未保存"
              : saved
                ? "规划已保存"
                : "尚未保存规划"}
        </span>
        <button onClick={() => setDiscard(true)} disabled={!hasDraft || saving}>
          重新载入
        </button>
        <button
          className="primary"
          disabled={
            saving || !!problems.length || !!stale || (!hasDraft && saved)
          }
          onClick={() => {
            const intent = editor.begin();
            if (!intent) return;
            void run(async () => {
              const receipt = await call<Project>("project.blueprint.save", {
                id: intent.id,
                blueprint: intent.blueprint,
                expectedRevision: intent.expectedRevision,
              });
              editor.confirm(intent, receipt);
            }, "已保存所提交的规划，未执行业务操作").finally(() =>
              editor.finish(intent),
            );
          }}
        >
          保存规划
        </button>
      </div>
      {stale && (
        <p className="blueprint-error" role="alert">
          已保存版本发生变化。草稿保留中，请重新载入后编辑。
        </p>
      )}
      {!!problems.length && (
        <p className="blueprint-error" role="alert">
          {problems.join("；")}
        </p>
      )}
      {discard && (
        <Dialog title="重新载入规划" close={() => setDiscard(false)}>
          <p>
            放弃本项目尚未保存的规划草稿，载入最新保存版本。不会修改游戏文件。
          </p>
          <footer>
            <button onClick={() => setDiscard(false)}>取消</button>
            <button
              className="danger"
              disabled={saving}
              onClick={() => {
                editor.discard();
                setDiscard(false);
              }}
            >
              放弃草稿并载入
            </button>
          </footer>
        </Dialog>
      )}
    </>
  );
}
