import { useEffect, useMemo, useState } from "react";
import { Dialog } from "../components";
import type { Mutate, ValidationRun } from "./types";
import { perform } from "./useValidation";

type ConfirmationScope = {
  identity: string;
  ids: ReadonlySet<string>;
};

export type EvidenceConfirmationIntent = {
  readonly identity: string;
  readonly selectedId: string;
};

export function evidenceConfirmationScope(
  run: ValidationRun,
): ConfirmationScope | undefined {
  if (
    run.status !== "completed" ||
    run.kind !== "visual" ||
    run.integrityError ||
    !run.projectId ||
    !run.id ||
    !run.snapshotId ||
    !run.evidence.length
  )
    return undefined;

  const ids = new Set<string>();
  const receipts: string[] = [];
  for (const evidence of run.evidence) {
    const { id, file, sha256, kind, point, start, end } = evidence;
    if (
      typeof id !== "string" ||
      !id ||
      typeof file !== "string" ||
      !file ||
      ids.has(id) ||
      (kind !== "image" && kind !== "video") ||
      typeof point !== "string" ||
      typeof sha256 !== "string" ||
      !/^[a-f0-9]{64}$/.test(sha256) ||
      !Number.isFinite(start) ||
      !Number.isFinite(end) ||
      start < 0 ||
      end < start
    )
      return undefined;
    ids.add(id);
    receipts.push(JSON.stringify([id, file, sha256, kind, point, start, end]));
  }
  // A reordering can leave the exact inspected objects unchanged.
  return {
    ids,
    identity: JSON.stringify([
      run.projectId,
      run.id,
      run.snapshotId,
      receipts.sort(),
    ]),
  };
}

export function planEvidenceConfirmation(
  scope: ConfirmationScope | undefined,
  selected?: string,
): EvidenceConfirmationIntent | undefined {
  if (!selected || !scope?.ids.has(selected)) return undefined;
  return { identity: scope.identity, selectedId: selected };
}

export function ConfirmEvidence({
  run,
  intent,
  mutate,
  busy,
  close,
  saved,
}: {
  run: ValidationRun;
  intent: EvidenceConfirmationIntent;
  mutate: Mutate;
  busy: boolean;
  close: () => void;
  saved: () => void;
}) {
  const scope = useMemo(() => evidenceConfirmationScope(run), [run]);
  const matches =
    scope?.identity === intent.identity && scope.ids.has(intent.selectedId);
  const [invalidated, setInvalidated] = useState(false);
  // Once changed, this dialog must not silently become valid again.
  useEffect(() => {
    if (!matches) setInvalidated(true);
  }, [matches]);
  const locked = invalidated || !matches;
  const [ids, setIds] = useState<string[]>(() =>
    matches ? [intent.selectedId] : [],
  );
  const maySubmit =
    !busy && !locked && ids.length > 0 && ids.every((id) => scope?.ids.has(id));

  return (
    <Dialog
      title="确认这次运行的画面正确"
      close={close}
      className="validation-dialog"
    >
      <p>
        你正在认可运行 <code>{run.id}</code>，游戏版本{" "}
        <code>{run.snapshotId}</code>。
      </p>
      <p>
        只勾选你已经查看的画面。完整认可全部必需证据后，才建立这条流程的用户基准；其他运行的结果不随之改变。
      </p>
      {locked && (
        <p role="alert">画面回执已变化，此次选择已失效。请返回重新查看。</p>
      )}
      <div className="validation-toolbar">
        <button
          disabled={locked || busy}
          onClick={() => setIds(run.evidence.map((e) => e.id))}
        >
          选中全部画面
        </button>
        <button disabled={locked || busy} onClick={() => setIds([])}>
          取消选择
        </button>
      </div>
      {run.evidence.map((e) => (
        <label className="check" key={e.id}>
          <input
            type="checkbox"
            disabled={locked || busy}
            checked={!locked && ids.includes(e.id)}
            onChange={(event) =>
              setIds(
                event.target.checked
                  ? [...ids, e.id]
                  : ids.filter((id) => id !== e.id),
              )
            }
          />
          {e.kind === "video" ? "视频" : "截图"} · {e.point} ·{" "}
          {e.start.toFixed(2)}–{e.end.toFixed(2)} s
        </label>
      ))}
      <footer>
        <button onClick={close}>返回查看</button>
        <button
          className="primary"
          disabled={!maySubmit}
          onClick={() => {
            if (!maySubmit) return;
            perform(
              mutate("validation.evidence.confirm", {
                runId: run.id,
                snapshotId: run.snapshotId,
                evidenceIds: ids,
              }).then(() => {
                saved();
                close();
              }),
            );
          }}
        >
          我已查看，确认所选画面正确
        </button>
      </footer>
    </Dialog>
  );
}
