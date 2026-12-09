import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import type { PreviewFrameReference } from "../../shared/object-publication";
import {
  savedSchema,
  type SavedPreviewFrame,
} from "../object-preview/saved-preview-frames";
import { PreviewFrameRegions } from "../object-preview/PreviewFrameRegions";
import type { ObjectPublication } from "./object-publication";

export function parseAttemptFrames(
  raw: unknown,
  projectId: string,
  runId: string,
  attemptId: string,
  reference?: PreviewFrameReference,
) {
  const frames = savedSchema.array().max(8).parse(raw);
  if (
    reference &&
    (frames.length !== 1 ||
      frames[0]?.id !== reference.frameId ||
      frames[0]?.runId !== reference.runId)
  )
    throw new Error("PREVIEW_FEEDBACK_REFERENCE_MISMATCH");
  for (const item of frames) {
    const target = item.source.target;
    if (
      item.projectId !== projectId ||
      item.source.runId !== item.runId ||
      !("attemptId" in target) ||
      target.projectId !== projectId ||
      target.runId !== runId ||
      target.attemptId !== attemptId ||
      target.checkpoint !== "output" ||
      !item.frame.frozen ||
      !item.selection ||
      item.selection.sequence !== item.frame.sequence ||
      item.selection.sha256 !== item.frame.sha256
    )
      throw new Error("PREVIEW_FEEDBACK_ATTEMPT_MISMATCH");
  }
  return frames;
}

type FrameChoice = {
  reference: PreviewFrameReference;
  savedAt: string;
  path: string;
  regions: number;
};
type Result<T> =
  | { key: string; phase: "reading" }
  | { key: string; phase: "ready"; value: T }
  | { key: string; phase: "error"; message: string };
type Reads = {
  recent?: Result<FrameChoice[]>;
  exact?: Result<SavedPreviewFrame>;
};
type Source = { projectId: string; sourceRunId: string; attemptId: string };
type FetchFrame = (reference?: PreviewFrameReference) => Promise<unknown>;
const referenceKey = ({ runId, frameId }: PreviewFrameReference) =>
  JSON.stringify({ runId, frameId });
const exactKey = (revision: number, reference: PreviewFrameReference) =>
  JSON.stringify([revision, referenceKey(reference)]);

function optionOf(frame: SavedPreviewFrame): FrameChoice {
  return {
    reference: { runId: frame.runId, frameId: frame.id },
    savedAt: frame.savedAt,
    path: frame.source.target.path,
    regions: frame.selection?.regions.length ?? 0,
  };
}

export class AttemptFrameReads {
  private state: Reads = {};
  private listeners = new Set<() => void>();
  private recentTicket = 0;
  private exactTicket = 0;

  constructor(
    private source: Source,
    private fetch: FetchFrame,
  ) {}
  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  cancelRecent = () => {
    this.recentTicket++;
  };
  cancelExact = () => {
    this.exactTicket++;
  };

  private update(patch: Partial<Reads>) {
    this.state = { ...this.state, ...patch };
    for (const listener of this.listeners) listener();
  }
  private parse(raw: unknown, reference?: PreviewFrameReference) {
    return parseAttemptFrames(
      raw,
      this.source.projectId,
      this.source.sourceRunId,
      this.source.attemptId,
      reference,
    );
  }
  readRecent = async (revision: number) => {
    const ticket = ++this.recentTicket;
    const key = String(revision);
    this.update({ recent: { key, phase: "reading" } });
    if (ticket !== this.recentTicket) return;
    try {
      const raw = await this.fetch();
      if (ticket !== this.recentTicket) return;
      // Recent data is only a menu. Do not retain its embedded PNGs, decoded
      // proof, or mutable selection. A chosen frame always takes an exact read.
      const value = this.parse(raw).map(optionOf);
      this.update({ recent: { key, phase: "ready", value } });
    } catch (reason) {
      if (ticket === this.recentTicket)
        this.update({
          recent: { key, phase: "error", message: String(reason) },
        });
    }
  };
  readExact = async (revision: number, reference?: PreviewFrameReference) => {
    const ticket = ++this.exactTicket;
    if (!reference) {
      if (this.state.exact) this.update({ exact: undefined });
      return;
    }
    const key = exactKey(revision, reference);
    this.update({ exact: { key, phase: "reading" } });
    if (ticket !== this.exactTicket) return;
    try {
      const raw = await this.fetch(reference);
      if (ticket !== this.exactTicket) return;
      const [value] = this.parse(raw, reference);
      this.update({ exact: { key, phase: "ready", value: value! } });
    } catch (reason) {
      if (ticket === this.exactTicket)
        this.update({
          exact: { key, phase: "error", message: String(reason) },
        });
    }
  };
}

export function AttemptFramePicker({
  session,
  attemptId,
  reference,
  onChange,
  onLoaded,
  label = "候选输出的编号存档帧",
  disabled = false,
  sourceRunId = session.review.target.runId,
}: {
  session: ObjectPublication;
  attemptId: string;
  reference?: PreviewFrameReference;
  onChange?: (reference: PreviewFrameReference | undefined) => void;
  onLoaded?: (frame: SavedPreviewFrame | undefined) => void;
  label?: string;
  disabled?: boolean;
  sourceRunId?: string;
}) {
  const [revision, setRevision] = useState(0);
  const editable = !!onChange;
  const runId = reference?.runId;
  const frameId = reference?.frameId;
  const projectId = session.review.projectId;
  const reads = useMemo(
    () =>
      new AttemptFrameReads({ projectId, sourceRunId, attemptId }, (bound) =>
        session.attemptFrames(attemptId, bound),
      ),
    [session, projectId, sourceRunId, attemptId],
  );
  const state = useSyncExternalStore(
    reads.subscribe,
    reads.getSnapshot,
    reads.getSnapshot,
  );
  useEffect(() => {
    if (!editable) return;
    void reads.readRecent(revision);
    return reads.cancelRecent;
  }, [reads, editable, revision]);
  useEffect(() => {
    void reads.readExact(
      revision,
      runId && frameId ? { runId, frameId } : undefined,
    );
    return reads.cancelExact;
  }, [reads, revision, runId, frameId]);

  const scope = reference ? exactKey(revision, reference) : "";
  const recent =
    state.recent?.key === String(revision) ? state.recent : undefined;
  const exact = scope && state.exact?.key === scope ? state.exact : undefined;
  const selected = exact?.phase === "ready" ? exact.value : undefined;
  const chosen = reference ? referenceKey(reference) : "";
  const options = recent?.phase === "ready" ? recent.value : [];
  const choices =
    selected &&
    !options.some((option) => referenceKey(option.reference) === chosen)
      ? [...options, optionOf(selected)]
      : options;
  const [readable, setReadable] = useState<{
    query: AttemptFrameReads;
    scope: string;
  }>();
  const ready = useCallback(
    (value: boolean) => {
      setReadable((known) =>
        value
          ? { query: reads, scope }
          : known?.query === reads && known.scope === scope
            ? undefined
            : known,
      );
    },
    [reads, scope],
  );
  const available =
    readable?.query === reads && readable.scope === scope
      ? selected
      : undefined;
  useEffect(() => {
    onLoaded?.(available);
    return () => onLoaded?.(undefined);
  }, [onLoaded, available]);

  return (
    <fieldset disabled={disabled}>
      <legend>{label}</legend>
      {editable && (
        <p>
          在此尝试的输出场景预览中冻结、框选并保存，然后刷新。显示最近 8
          帧，已绑定的历史帧单独读取。
        </p>
      )}
      <button type="button" onClick={() => setRevision((value) => value + 1)}>
        刷新编号存档
      </button>
      {editable && recent?.phase !== "ready" && recent?.phase !== "error" && (
        <p role="status">正在读取最近编号存档…</p>
      )}
      {recent?.phase === "error" && (
        <p role="alert">无法读取最近编号存档：{recent.message}</p>
      )}
      {reference && exact?.phase !== "ready" && exact?.phase !== "error" && (
        <p role="status">正在核对所选编号帧…</p>
      )}
      {exact?.phase === "error" && (
        <p role="alert">无法读取所选编号帧：{exact.message}</p>
      )}
      {editable && (
        <select
          aria-label={
            label === "候选输出的编号存档帧" ? "候选反馈编号帧" : label
          }
          value={chosen}
          onChange={(event) => {
            const value = event.currentTarget.value;
            if (!value) onChange?.(undefined);
            else {
              const option = choices.find(
                (item) => referenceKey(item.reference) === value,
              );
              if (option) onChange?.(option.reference);
            }
          }}
        >
          <option value="">不附加存档帧</option>
          {reference &&
            !choices.some(
              (option) => referenceKey(option.reference) === chosen,
            ) && <option value={chosen}>原帧尚未读取（保留引用）</option>}
          {choices.map((option) => {
            const key = referenceKey(option.reference);
            return (
              <option key={key} value={key}>
                {option.savedAt} · {option.path} · {option.regions} 个区域
              </option>
            );
          })}
        </select>
      )}
      {reference && (
        <p>
          原始存档：{reference.runId} / {reference.frameId}
        </p>
      )}
      {selected && (
        <PreviewFrameRegions
          key={scope + selected.id}
          frame={selected.frame}
          selection={selected.selection}
          onReady={ready}
        />
      )}
      <p>
        保留原
        PNG、编号意见及相机来源。二维区域不代表三维命中；发布后须重新定位。模型图片传输上限为
        1 MiB，超限只返回来源及大小限制。
      </p>
    </fieldset>
  );
}
