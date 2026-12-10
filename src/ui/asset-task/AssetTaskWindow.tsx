import { useCallback, useLayoutEffect, useRef, useState } from "react";
import type {
  AssetAnnotation,
  AssetFrame,
  AssetReference,
  Point,
} from "../../shared/asset-task";
import { call, statusNames } from "../api";
import { TaskConversation } from "../TaskConversation";
import { useNotify } from "../Notifications";
import { AssetPreview, assetReferenceMode } from "./AssetPreview";
import { AssetProgress } from "./AssetProgress";
import { AssetTitlebar } from "./AssetTitlebar";
import { FeedbackComposer } from "./FeedbackComposer";
import { FeedbackHistory } from "./FeedbackHistory";
import { DeliveryPanel } from "./DeliveryPanel";
import { DeliveryReviewDraft } from "./delivery-review-draft";
import { useAssetState } from "./use-asset-state";
import { useObserver } from "./use-observer";
import { assetReferenceTabVisits } from "./asset-reference-tab-intent";
import "./asset-task-window.css";
import "./asset-preview.css";

const tabs = {
  feedback: "制作与修改",
  conversation: "对话与决策",
  history: "处理记录",
  delivery: "阶段交付",
} as const;

export function AssetTaskWindow({ id }: { id: string }) {
  const { state, error, run } = useAssetState(id);
  const notify = useNotify();
  const [deliveryReview] = useState(() => new DeliveryReviewDraft());
  const finished =
    state?.task.status === "completed" || state?.task.status === "rolledBack";
  const observer = useObserver(id, finished);
  const [tab, setTab] = useState<keyof typeof tabs>("feedback");
  const [tabVisits] = useState(assetReferenceTabVisits);
  const selectTab = (next: keyof typeof tabs) => {
    tabVisits.navigated();
    setTab(next);
  };
  const [conversationId, setConversationId] = useState(id);
  const [reference, setReference] = useState<AssetReference | null>(null);
  const [annotations, setAnnotations] = useState<AssetAnnotation[]>([]);
  const [locked, setLocked] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const lock = useCallback((value: boolean) => setLocked(value), []);
  const referenceMode = assetReferenceMode(id, state);
  const scopedProject = state?.project.id;
  const permit = useRef<{ mode: "annotate" | "observe" } | null>(null);
  const referenceBusy = useRef(false);
  // A pending capture can settle after the composer is replaced by stage
  // delivery. Do not add a pick, attach a result, or navigate for another scope.
  useLayoutEffect(() => {
    permit.current =
      referenceMode === "unavailable" ? null : { mode: referenceMode };
    return () => {
      permit.current = null;
    };
  }, [id, scopedProject, referenceMode, finished]);
  const feedbackLocked = referenceMode === "annotate" && locked;
  const { display, status } = observer;
  const canCapture =
    referenceMode !== "unavailable" &&
    (finished
      ? !!state?.asset.lastFrame
      : !!display &&
        !!status?.connected &&
        display.frame.sessionId === status.sessionId &&
        display.frame.generation === status.generation);
  const freezeFrame = (frame: AssetFrame) =>
    call<AssetReference>("assetTask.freeze", {
      id,
      frameId: frame.id,
      sessionId: frame.sessionId,
    });
  const capture = async () => {
    if (!permit.current)
      throw new Error("当前任务和项目回执不一致，暂不能保存画面。");
    if (finished && state?.asset.lastFrame) return state.asset.lastFrame;
    if (!canCapture || !display)
      throw new Error("没有可定格的当前画面，请等待观察连接恢复。");
    return freezeFrame(display.frame);
  };
  const beginReferenceAction = (mode: "annotate" | "observe") => {
    const scope = permit.current;
    if (scope?.mode !== mode || referenceBusy.current || feedbackLocked) return;
    referenceBusy.current = true;
    setSelecting(true);
    return { permit: scope, tabVisit: tabVisits.capture() };
  };
  const finishReferenceAction = () => {
    referenceBusy.current = false;
    setSelecting(false);
  };
  const attachReference = (image: AssetReference, visit: symbol) => {
    setReference(image);
    setAnnotations([]);
    if (tabVisits.matches(visit)) setTab("feedback");
    else
      notify({
        tone: "success",
        text: "已定格画面，可回到“制作与修改”继续标注。",
      });
  };
  const freeze = () => {
    if (!canCapture || (referenceMode === "observe" && finished)) return;
    const scope = beginReferenceAction(referenceMode);
    if (!scope) return;
    void run(async () => {
      const image = await capture();
      if (permit.current !== scope.permit) return;
      if (scope.permit.mode === "observe") {
        notify({ tone: "success", text: "已保存观察画面" });
        return;
      }
      attachReference(image, scope.tabVisit);
    }).finally(finishReferenceAction);
  };
  const pick = (frame: AssetFrame, point: Point) => {
    if (referenceMode !== "annotate" || !canCapture) return;
    const scope = beginReferenceAction("annotate");
    if (!scope) return;
    void run(async () => {
      const fixed = await freezeFrame(frame);
      if (permit.current !== scope.permit) return;
      const selected = await call<AssetReference>("assetTask.pick", {
        id,
        referenceId: fixed.id,
        point,
      });
      if (permit.current !== scope.permit) return;
      attachReference(selected, scope.tabVisit);
    }).finally(finishReferenceAction);
  };
  const openConversation = (target: string) => {
    setConversationId(target);
    selectTab("conversation");
  };
  const conversation =
    state?.tasks.find((task) => task.id === conversationId) ?? state?.task;
  return (
    <main className="asset-task-window">
      <AssetTitlebar
        title={
          state
            ? `${state.project.name} · ${state.task.title} · 资产制作`
            : "Beaver · 资产制作"
        }
      />
      {state ? (
        <>
          <header className="asset-task-context">
            <div>
              <strong>{state.task.title}</strong>
              <span>{statusNames[state.task.status]}</span>
              <small>绑定任务：{id}</small>
            </div>
            <div className="asset-toolbar">
              {state.task.parentTaskId && (
                <button
                  onClick={() => openConversation(state.task.parentTaskId!)}
                >
                  查看关联任务对话
                </button>
              )}
              <button onClick={() => openConversation(id)}>当前任务对话</button>
            </div>
          </header>
          {error && (
            <p className="asset-notice" role="status">
              {error} · 显示最后读取的任务记录。
            </p>
          )}
          <div className="asset-task-content">
            <AssetPreview
              id={id}
              observer={observer}
              finished={finished}
              saved={state.asset.lastFrame}
              locked={feedbackLocked || selecting}
              referenceMode={referenceMode}
              openDelivery={() => {
                if (permit.current?.mode === "observe") selectTab("delivery");
              }}
              freeze={freeze}
              pick={pick}
            />
            <aside className="asset-task-side">
              <nav className="asset-task-tabs" aria-label="制作窗口内容">
                {Object.entries(tabs).map(([value, label]) => (
                  <button
                    key={value}
                    aria-pressed={tab === value}
                    onClick={() => selectTab(value as keyof typeof tabs)}
                  >
                    {label}
                    {value === "history" &&
                      ` (${state.asset.feedback.filter((feedback) => !["completed", "cancelled", "forwarded"].includes(feedback.status)).length})`}
                  </button>
                ))}
              </nav>
              <div
                hidden={tab !== "feedback"}
                className="asset-task-panel asset-task-scroll"
              >
                <AssetProgress asset={state.asset} status={state.task.status} />
                {state.asset.delivery ? (
                  <p className="asset-notice">
                    本任务按阶段交付。请在“阶段交付”中查看候选文件、批准或提出修改意见。
                    <button onClick={() => selectTab("delivery")}>
                      查看交付{state.asset.delivery.pending ? " · 待审批" : ""}
                    </button>
                  </p>
                ) : referenceMode === "annotate" ? (
                  <FeedbackComposer
                    id={id}
                    reference={reference}
                    annotations={annotations}
                    select={setReference}
                    mark={setAnnotations}
                    capture={capture}
                    canCapture={canCapture}
                    finished={finished}
                    run={run}
                    lock={lock}
                    blocked={selecting}
                  />
                ) : (
                  <p className="asset-notice">
                    当前任务和项目回执不一致，暂不能提交修改意见。
                  </p>
                )}
              </div>
              <div
                hidden={tab !== "conversation"}
                className="asset-task-panel asset-task-conversation"
              >
                {conversation && (
                  <>
                    {conversation.id !== id && (
                      <p className="asset-notice">
                        正在查看关联任务；左侧观察与修改仍绑定{" "}
                        {state.task.title}。
                        <button onClick={() => openConversation(id)}>
                          返回绑定任务
                        </button>
                      </p>
                    )}
                    <TaskConversation
                      key={conversation.id}
                      paneVisible={tab === "conversation"}
                      task={conversation}
                      tasks={state.tasks}
                      run={run}
                      back={() => {
                        setConversationId(id);
                        selectTab("feedback");
                      }}
                      open={openConversation}
                    />
                  </>
                )}
              </div>
              <div
                hidden={tab !== "history"}
                className="asset-task-panel asset-task-scroll"
              >
                <FeedbackHistory id={id} asset={state.asset} run={run} />
              </div>
              {tab === "delivery" && referenceMode !== "unavailable" && (
                <div className="asset-task-panel asset-task-scroll">
                  <DeliveryPanel
                    key={JSON.stringify([state.project.id, id])}
                    id={id}
                    projectId={state.project.id}
                    review={deliveryReview}
                    asset={state.asset}
                    status={state.task.status}
                    run={run}
                  />
                </div>
              )}
            </aside>
          </div>
        </>
      ) : (
        <div className="asset-window-loading">
          <h1>资产制作窗口</h1>
          <p role="status">{error || "正在读取任务…"}</p>
        </div>
      )}
    </main>
  );
}
