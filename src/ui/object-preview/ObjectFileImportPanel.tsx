import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import type { ImportHistoryReceipt } from "../../shared/object-import-history";
import { call } from "../api";
import { FileImportSession } from "./object-file-import";

type ResultLabel = {
  kind: "root" | "dependency" | "group" | "file";
  name: string;
  source: string;
};

function mappedId(mapping: Record<string, string>, source: string) {
  return Object.hasOwn(mapping, source) ? mapping[source] : undefined;
}

export function labelImportedObjects(
  projectId: string,
  preparationId: string,
  sourceKind: ImportHistoryReceipt["kind"],
  ids: readonly string[],
  receipt?: ImportHistoryReceipt,
) {
  const labels = new Map<string, ResultLabel>();
  if (
    !ids.length ||
    !receipt ||
    receipt.targetProjectId !== projectId ||
    receipt.preparationId !== preparationId ||
    receipt.kind !== sourceKind
  )
    return labels;

  const targets = new Set(ids);
  const ambiguous = new Set<string>();
  const remember = (id: string | undefined, label: ResultLabel) => {
    if (!id || !targets.has(id) || ambiguous.has(id)) return;
    if (labels.has(id)) {
      labels.delete(id);
      ambiguous.add(id);
    } else labels.set(id, label);
  };
  if (receipt.kind === "project") {
    const chosen = receipt.versions.find(
      (version) =>
        version.objectId === receipt.sourceObjectId &&
        version.versionId === receipt.acceptedVersionId,
    );
    if (chosen) {
      remember(mappedId(receipt.identityMap.objects, chosen.objectId), {
        kind: "root",
        name: chosen.name,
        source: chosen.objectId + "/" + chosen.versionId,
      });
    }
    const seen = new Set([receipt.sourceObjectId]);
    for (const version of receipt.versions) {
      if (seen.has(version.objectId)) continue;
      seen.add(version.objectId);
      remember(mappedId(receipt.identityMap.objects, version.objectId), {
        kind: "dependency",
        name: version.name,
        source: version.objectId + "/" + version.versionId,
      });
    }
  } else {
    const grouped = new Set<string>();
    for (const group of receipt.groups) {
      for (const path of group.paths) grouped.add(path);
      remember(mappedId(receipt.identityMap.groups, group.id), {
        kind: "group",
        name: group.name,
        source: group.id,
      });
    }
    for (const file of receipt.source.files) {
      if (grouped.has(file.path)) continue;
      remember(mappedId(receipt.identityMap.files, file.path), {
        kind: "file",
        name: file.relativePath,
        source: file.path,
      });
    }
  }
  return labels;
}

const sourceLabels: Record<ResultLabel["kind"], string> = {
  root: "根对象",
  dependency: "固定依赖",
  group: "文件分组",
  file: "来源文件",
};

export function ObjectFileImportPanel({
  projectId,
  preparationId,
  receipt,
  openObject,
  sourceKind = "files",
}: {
  projectId: string;
  preparationId: string;
  receipt?: ImportHistoryReceipt;
  openObject?: (projectId: string, objectId: string) => void;
  sourceKind?: "files" | "project";
}) {
  const [session] = useState(
    () => new FileImportSession(projectId, preparationId, call, sourceKind),
  );
  const [confirmed, setConfirmed] = useState(false);
  const state = useSyncExternalStore(
    session.subscribe,
    session.getSnapshot,
    session.getSnapshot,
  );
  useEffect(() => {
    void session.refresh();
    return () => session.cancel();
  }, [session]);
  const operation = state.operation;
  const status = operation?.state;
  const labels = useMemo(
    () =>
      labelImportedObjects(
        projectId,
        preparationId,
        sourceKind,
        operation?.state === "importedPendingValidation"
          ? operation.objectIds
          : [],
        receipt,
      ),
    [projectId, preparationId, sourceKind, operation, receipt],
  );
  return (
    <section
      aria-label={sourceKind === "files" ? "正式文件导入" : "正式项目对象导入"}
    >
      <h3>
        {sourceKind === "files"
          ? "正式导入文件和文件夹"
          : "正式导入对象及固定依赖"}
      </h3>
      {sourceKind === "project" ? (
        <p>
          复制冻结版本及固定依赖闭包，创建新的对象、组件和版本身份并保存来源。
          保留项目内原相对路径和文件内容，目标已有同路径文件时报告冲突，不覆盖。
          同一依赖的多个版本均保留；工作目录使用根对象所选版本和依赖的首个冻结版本。
          闭包外的组织父对象不导入。源项目保持原样；每次最多 512 MiB、1024
          个对象。
        </p>
      ) : (
        <p>
          每个分组登记为一个对象，未分组文件各自登记。文件复制到 imports/
          {preparationId}/root-N/
          下，同一来源根目录内保留相对布局；不改写文件内容或跨根目录引用。若逐个选中文件并将单个
          glTF/GLB
          与其子目录素材归到同一组，已选素材会保留在模型的对应位置，不会附带未选文件。
          源文件保留，目标文件不覆盖。每次最多 512 MiB、1024
          个对象，每个对象最多 1024 个文件。
        </p>
      )}
      <p>
        导入版本标记为“导入待验证”，不能作为已接受引用；本次不运行 Godot
        或批准资源。
      </p>
      {(!status || status === "applying") && (
        <>
          <label>
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
            />
            确认按以上冻结准备和目录布局导入
          </label>
          <button
            type="button"
            disabled={!state.loaded || state.busy || !confirmed}
            onClick={() => void session.commit()}
          >
            {status === "applying" ? "继续原导入" : "确认正式导入"}
          </button>
        </>
      )}
      {(status === "applying" || status === "aborting") && (
        <button
          type="button"
          disabled={state.busy}
          onClick={() => void session.abort()}
        >
          {status === "aborting" ? "重试中止清理" : "中止并清理本次写入"}
        </button>
      )}
      <button
        type="button"
        disabled={state.busy}
        onClick={() => void session.refresh()}
      >
        查询导入状态
      </button>
      {state.busy && (
        <p role="status">正在处理；关闭后可从准备历史查询结果。</p>
      )}
      {status === "applying" && (
        <p role="status">内容已冻结，导入尚未完成；可离线继续原请求或中止。</p>
      )}
      {status === "aborting" && (
        <p role="status">
          中止清理未完成，外部修改保持原样。保存冲突文件后移出本次目标路径，再重试清理。
        </p>
      )}
      {status === "aborted" && (
        <p role="status">
          已中止，准备记录仍保留；如需重新导入，请创建新准备。
        </p>
      )}
      {operation?.state === "importedPendingValidation" && (
        <>
          <p role="status">导入完成，待验证。重复请求不会再创建对象。</p>
          <ImportedObjects
            ids={operation.objectIds}
            labels={labels}
            openObject={
              openObject ? (id) => openObject(projectId, id) : undefined
            }
          />
        </>
      )}
      {(state.error || operation?.error) && (
        <p role="alert">{state.error || operation?.error}</p>
      )}
    </section>
  );
}

function ImportedObjects({
  ids,
  labels,
  openObject,
}: {
  ids: string[];
  labels: ReadonlyMap<string, ResultLabel>;
  openObject?: (id: string) => void;
}) {
  const root = ids.find((id) => labels.get(id)?.kind === "root");
  const order = root ? [root, ...ids.filter((id) => id !== root)] : ids;
  const counts = new Map<string, number>();
  for (const id of ids) {
    const label = labels.get(id);
    if (label) counts.set(label.name, (counts.get(label.name) ?? 0) + 1);
  }
  return (
    <ul aria-label="已导入的目标对象">
      {order.map((id) => {
        const label = labels.get(id);
        const duplicate = !!label && (counts.get(label.name) ?? 0) > 1;
        return (
          <li key={id} style={{ overflowWrap: "anywhere" }}>
            {label && (
              <span title={label.source}>
                {sourceLabels[label.kind]}：{label.name} ·{" "}
              </span>
            )}
            {duplicate && <small>来源：{label?.source} · </small>}
            <code>{id}</code>
            {openObject && (
              <button
                type="button"
                aria-label={
                  duplicate && label
                    ? `打开导入对象：${label.name}（${label.source}，${id}）`
                    : undefined
                }
                onClick={() => openObject(id)}
              >
                {label ? `打开导入对象：${label.name}` : "打开导入对象"}
              </button>
            )}
          </li>
        );
      })}
    </ul>
  );
}
