import { useEffect, useId, useState, useSyncExternalStore } from "react";
import { ObjectScenePreview } from "../object-preview/ObjectScenePreview";
import {
  scenePreviewKind,
  type SceneTarget,
} from "../object-preview/object-scene-preview";
import type { ObjectCandidateReport } from "../../shared/object-candidate-review";
import type { ObjectAttemptFile } from "./object-attempt-file";
import { ObjectAttemptFilePreview } from "./ObjectAttemptFilePreview";

type File = ObjectCandidateReport["files"][number];
type AttemptSceneTarget = Extract<SceneTarget, { attemptId: string }>;
export type CandidateModelScope = Pick<
  AttemptSceneTarget,
  "projectId" | "runId" | "attemptId"
>;
type OpenModel = { viewer: ObjectAttemptFile; target: AttemptSceneTarget };

export function candidateModelTarget(
  scope: CandidateModelScope | undefined,
  file: File,
): AttemptSceneTarget | undefined {
  if (
    !scope ||
    !file.after ||
    !/^[a-f0-9]{64}$/.test(file.after) ||
    scenePreviewKind(file.path) !== "static-model"
  )
    return;
  return {
    ...scope,
    checkpoint: "output",
    path: file.path,
    sha256: file.after,
  };
}

function matchesScope(
  scope: CandidateModelScope | undefined,
  target: AttemptSceneTarget,
) {
  return (
    scope?.projectId === target.projectId &&
    scope.runId === target.runId &&
    scope.attemptId === target.attemptId
  );
}

const noViewer = () => null;
const noSubscription = () => () => {};

export function openCandidateOutput(viewer: ObjectAttemptFile, file: File) {
  // `before` belongs to the original run baseline, not this attempt's input.
  if (file.after) return viewer.open("output", file.path, file.after);
}

export function ObjectCandidateReviewFiles({
  files,
  viewer,
  modelScope,
  visible = true,
}: {
  files: File[];
  viewer?: ObjectAttemptFile;
  modelScope?: CandidateModelScope;
  visible?: boolean;
}) {
  const state = useSyncExternalStore(
    viewer?.subscribe ?? noSubscription,
    viewer?.getSnapshot ?? noViewer,
    viewer?.getSnapshot ?? noViewer,
  );
  useEffect(() => viewer?.cancel, [viewer]);
  const [model, setModel] = useState<OpenModel>();
  const panel = useId();
  const activeModel =
    model &&
    model.viewer === viewer &&
    matchesScope(modelScope, model.target) &&
    files.some(
      (file) =>
        file.path === model.target.path && file.after === model.target.sha256,
    )
      ? model.target
      : undefined;
  if (model && !activeModel) setModel(undefined);

  return (
    <>
      <h5>相对原始制作基线的完整文件清单</h5>
      {viewer && (
        <p>
          预览只读取此审阅的冻结候选输出，不读取当前项目或已发布版本。删除项只有基线摘要。
        </p>
      )}
      <ul>
        {files.map((file) => {
          const modelTarget = viewer
            ? candidateModelTarget(modelScope, file)
            : undefined;
          const modelOpen =
            !!modelTarget &&
            activeModel?.path === modelTarget.path &&
            activeModel.sha256 === modelTarget.sha256;
          const current = state?.request;
          const selected =
            current?.checkpoint === "output" &&
            current.path === file.path &&
            current.sha256 === file.after;
          return (
            <li key={file.path} style={{ overflowWrap: "anywhere" }}>
              {file.path} ·{" "}
              {file.before === file.after
                ? "未变更"
                : !file.before
                  ? "新增"
                  : !file.after
                    ? "删除"
                    : "修改"}
              {file.reference ? " · 固定引用" : ""} · 登记归属：
              {file.owners.join(", ") || "未登记"}
              <p>
                基线 SHA-256：{file.before ?? "无"} / 候选 SHA-256：
                {file.after ?? "无"}
              </p>
              {viewer && file.after && (
                <>
                  <button
                    type="button"
                    aria-label={`查看候选输出：${file.path}`}
                    aria-expanded={selected}
                    onClick={() => {
                      setModel(undefined);
                      void openCandidateOutput(viewer, file);
                    }}
                  >
                    查看候选输出
                  </button>
                  {modelTarget && (
                    <button
                      type="button"
                      aria-label={`查看候选模型预览：${file.path}`}
                      aria-expanded={modelOpen}
                      aria-controls={modelOpen ? panel : undefined}
                      onClick={() => {
                        if (modelOpen) setModel(undefined);
                        else {
                          viewer.cancel();
                          setModel({ viewer, target: modelTarget });
                        }
                      }}
                    >
                      静态模型预览
                    </button>
                  )}
                  {selected && (
                    <ObjectAttemptFilePreview
                      session={viewer}
                      visible={visible}
                      hideStaticModel={!!modelTarget}
                    />
                  )}
                  {modelOpen && activeModel && (
                    <div id={panel}>
                      <ObjectScenePreview
                        target={activeModel}
                        visible={visible}
                      />
                    </div>
                  )}
                </>
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}
