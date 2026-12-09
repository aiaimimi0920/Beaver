import { useEffect, useSyncExternalStore } from "react";
import type { ObjectCandidateReport } from "../../shared/object-candidate-review";
import type { ObjectAttemptFile } from "./object-attempt-file";
import { ObjectAttemptFilePreview } from "./ObjectAttemptFilePreview";

type File = ObjectCandidateReport["files"][number];
const noViewer = () => null;
const noSubscription = () => () => {};

export function openCandidateOutput(viewer: ObjectAttemptFile, file: File) {
  // `before` belongs to the original run baseline, not this attempt's input.
  if (file.after) return viewer.open("output", file.path, file.after);
}

export function ObjectCandidateReviewFiles({
  files,
  viewer,
}: {
  files: File[];
  viewer?: ObjectAttemptFile;
}) {
  const state = useSyncExternalStore(
    viewer?.subscribe ?? noSubscription,
    viewer?.getSnapshot ?? noViewer,
    viewer?.getSnapshot ?? noViewer,
  );
  useEffect(() => viewer?.cancel, [viewer]);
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
                    onClick={() => void openCandidateOutput(viewer, file)}
                  >
                    查看候选输出
                  </button>
                  {selected && <ObjectAttemptFilePreview session={viewer} />}
                </>
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}
