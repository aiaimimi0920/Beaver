import { useCallback, useEffect, useRef, useState } from "react";
import { call } from "../api";
import {
  OBJECT_TASK_DRAFT_ID,
  type ObjectTaskWorkspaceState,
} from "./object-task-workspace";
import {
  ObjectTaskPlanningProposal,
  type PlanningProposalSession,
} from "./ObjectTaskPlanningProposal";
import { ObjectPlanningQuestions } from "./ObjectPlanningQuestions";
import { watchPlanningState } from "./object-task-planning-refresh";
import {
  clarificationAnswers,
  clarificationScope,
  clarificationText,
  editClarificationDraft,
  emptyClarificationDraft,
  retainClarificationDraft,
  type PlanningQuestion,
} from "./planning-clarification";

type PlanningStatus =
  | "running"
  | "awaitingInput"
  | "proposed"
  | "adopted"
  | "cancelled"
  | "failed"
  | "interrupted";
type Session = PlanningProposalSession & {
  id: string;
  projectId: string;
  revision: number;
  roundId: string;
  round: number;
  status: PlanningStatus;
  questions: PlanningQuestion[];
  error?: string | null;
  input: PlanningProposalSession["input"] & { draftId?: string };
};
type Props = {
  projectId: string;
  state: Extract<ObjectTaskWorkspaceState, { kind: "ready" }>;
};

const id = () => crypto.randomUUID();
const readError = "读取规划状态失败，请稍后重试。";
const statusLabels = {
  running: "正在规划",
  awaitingInput: "等待回答",
  proposed: "提案待审阅",
  adopted: "已采纳到草稿，尚未提交",
  cancelled: "已取消规划",
  failed: "规划失败",
  interrupted: "规划已中断",
} satisfies Record<PlanningStatus, string>;

export function ObjectTaskPlanningPanel(props: Props) {
  return <ProjectPlanningPanel key={props.projectId} {...props} />;
}

function ProjectPlanningPanel({ projectId, state }: Props) {
  const [goal, setGoal] = useState("");
  const [acceptance, setAcceptance] = useState("");
  const [answers, setAnswers] = useState(emptyClarificationDraft);
  const [session, setSession] = useState<Session | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [readState, setReadState] = useState<
    "loading" | "ready" | "unconfirmed"
  >("loading");
  const [submitting, setSubmitting] = useState(false);
  const requests = useRef({ submitting: false, reading: false, generation: 0 });
  const watch = useRef<ReturnType<typeof watchPlanningState> | null>(null);
  const resumeIntent = useRef<{
    sessionId: string;
    expectedRevision: number;
    requestId: string;
  } | null>(null);
  const locked =
    Boolean(state.committedRequestId) ||
    state.operation !== "idle" ||
    Boolean(state.conflict);
  const status = session?.status;
  const active = status === "running" || status === "awaitingInput";
  const confirmed = readState === "ready";
  const scope = clarificationScope(projectId, session);
  const payload = clarificationAnswers(answers, scope);
  const acceptSession = useCallback(
    (next: Session | null) => {
      if (
        next &&
        (next.projectId !== projectId ||
          (next.input.draftId !== undefined &&
            next.input.draftId !== OBJECT_TASK_DRAFT_ID))
      )
        throw Error("规划状态与当前项目或草稿不一致");
      const nextScope = clarificationScope(projectId, next);
      if (
        resumeIntent.current &&
        (!next ||
          next.status !== "interrupted" ||
          next.id !== resumeIntent.current.sessionId ||
          next.revision !== resumeIntent.current.expectedRevision)
      )
        resumeIntent.current = null;
      setSession(next);
      setAnswers((previous) => retainClarificationDraft(previous, nextScope));
      setReadState("ready");
    },
    [projectId],
  );
  const refresh = useCallback(async () => {
    if (requests.current.submitting || requests.current.reading) return;
    requests.current.reading = true;
    const { generation } = requests.current;
    try {
      const result = await call<Session | null>("objectTaskPlanning.get", {
        projectId,
        draftId: OBJECT_TASK_DRAFT_ID,
      });
      if (generation === requests.current.generation) {
        acceptSession(result);
        setMessage((previous) => (previous === readError ? null : previous));
      }
    } catch {
      if (generation === requests.current.generation) {
        setReadState("unconfirmed");
        setMessage(readError);
      }
    } finally {
      requests.current.reading = false;
      watch.current?.settled();
    }
  }, [projectId, acceptSession]);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  useEffect(() => {
    if (status !== "running" && status !== "awaitingInput") return;
    const current = watchPlanningState({
      projectId,
      status,
      subscribe: window.beaver.onPlanningChange,
      every: (notify, milliseconds) => {
        const timer = window.setInterval(notify, milliseconds);
        return () => window.clearInterval(timer);
      },
      canRead: () => !requests.current.reading && !requests.current.submitting,
      read: refresh,
    });
    watch.current = current;
    window.addEventListener("focus", current.invalidate);
    return () => {
      if (watch.current === current) watch.current = null;
      window.removeEventListener("focus", current.invalidate);
      current.close();
    };
  }, [projectId, status, refresh]);
  const run = async (
    operation: () => Promise<Session>,
    settled?: (next: Session) => void,
    requireRecheckOnError = false,
  ) => {
    if (requests.current.submitting) return;
    requests.current.submitting = true;
    requests.current.generation++;
    setSubmitting(true);
    try {
      setMessage(null);
      const next = await operation();
      acceptSession(next);
      settled?.(next);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
      if (requireRecheckOnError) setReadState("unconfirmed");
    } finally {
      requests.current.submitting = false;
      setSubmitting(false);
      watch.current?.settled();
    }
  };
  const start = () => {
    if (!confirmed || locked || state.dirty || !goal.trim()) return;
    return run(() =>
      call<Session>("objectTaskPlanning.start", {
        projectId,
        requestId: id(),
        draftId: OBJECT_TASK_DRAFT_ID,
        expectedDraftRevision: state.draftRevision,
        expectedPlanRevision: state.planRevision,
        goal,
        acceptance,
        askRatio: 30,
      }),
    );
  };
  const answer = () => {
    if (!session || !payload || !confirmed || locked) return;
    return run(
      () =>
        call<Session>("objectTaskPlanning.answer", {
          projectId,
          sessionId: session.id,
          requestId: id(),
          expectedRevision: session.revision,
          answers: payload,
        }),
      undefined,
      true,
    );
  };
  const mutate = (method: "cancel" | "adopt") => {
    if (!session) return;
    return run(
      () =>
        call<Session>(`objectTaskPlanning.${method}`, {
          projectId,
          sessionId: session.id,
          requestId: id(),
          expectedRevision: session.revision,
        }),
      (next) => {
        if (method === "cancel" && next.status === "cancelled") {
          setGoal(session.input.goal);
          setAcceptance(session.input.acceptance);
        }
      },
    );
  };
  const interrupted = session?.status === "interrupted" ? session : null;
  const resumeBlock =
    interrupted &&
    (!confirmed
      ? "请先重新读取规划状态。"
      : locked || state.dirty
        ? "请先处理草稿锁定、冲突或未保存的修改。"
        : interrupted.conflict ||
            interrupted.input.expectedDraftRevision !== state.draftRevision ||
            interrupted.input.expectedPlanRevision !== state.planRevision ||
            interrupted.input.expectedPlanRevision !==
              state.snapshot.planRevision
          ? "草稿或计划版本已变化，不能继续这次规划。可基于当前版本开始新规划。"
          : !Number.isInteger(interrupted.round) || interrupted.round >= 12
            ? "当前规划不能再开启新的问答回合。"
            : null);
  const resume = () => {
    if (!interrupted || resumeBlock) return;
    const request = (resumeIntent.current ??= {
      sessionId: interrupted.id,
      requestId: id(),
      expectedRevision: interrupted.revision,
    });
    return run(
      () =>
        call<Session>("objectTaskPlanning.resume", {
          projectId,
          ...request,
        }),
      undefined,
      true,
    );
  };
  return (
    <section className="object-task-planning" aria-label="Codex 对象任务规划">
      <h3>Codex 规划</h3>
      <p>Codex 只能提出问题或草稿提案；采纳后仍需人工提交任务。</p>
      {!active && session?.status !== "proposed" && (
        <>
          <label>
            目标
            <input
              value={goal}
              onChange={(event) => setGoal(event.target.value)}
            />
          </label>
          <label>
            验收要求
            <textarea
              value={acceptance}
              onChange={(event) => setAcceptance(event.target.value)}
            />
          </label>
          <button
            disabled={
              !confirmed || !goal.trim() || state.dirty || locked || submitting
            }
            onClick={() => void start()}
          >
            开始规划
          </button>
        </>
      )}
      {readState === "loading" && <p role="status">正在读取规划状态…</p>}
      {session && (
        <p role="status">
          {confirmed ? "" : "上次确认："}
          {statusLabels[session.status]}
        </p>
      )}
      {interrupted && (
        <div>
          <p>
            继续上次规划会沿用原目标与已提交的回答，开始新的规划回合；不会提交草稿或开始执行对象任务。
          </p>
          {resumeBlock && <p role="status">{resumeBlock}</p>}
          <button
            type="button"
            disabled={submitting || !!resumeBlock}
            onClick={() => void resume()}
          >
            继续上次规划
          </button>
        </div>
      )}
      {scope && (
        <ObjectPlanningQuestions
          key={scope.key}
          questions={scope.questions}
          answerFor={(question) => clarificationText(answers, scope, question)}
          onAnswer={(question, value) =>
            setAnswers((current) =>
              editClarificationDraft(current, scope, question, value),
            )
          }
        />
      )}
      {session?.status === "awaitingInput" && (
        <>
          {!scope && (
            <p role="alert">当前问题记录无法核对，请重新读取规划状态。</p>
          )}
          <button
            disabled={locked || submitting || !confirmed || !payload}
            onClick={() => void answer()}
          >
            提交回答
          </button>
        </>
      )}
      {active && (
        <button disabled={submitting} onClick={() => void mutate("cancel")}>
          取消规划
        </button>
      )}
      {session?.status === "proposed" && (
        <ObjectTaskPlanningProposal
          session={session}
          state={state}
          submitting={submitting}
          onAdopt={() => void mutate("adopt")}
          onDiscard={() => void mutate("cancel")}
        />
      )}
      {session?.error && <p role="alert">{session.error}</p>}
      {(message || (session?.status === "awaitingInput" && !scope)) && (
        <div>
          {message && <p role="alert">{message}</p>}
          <button
            disabled={submitting}
            onClick={() => {
              setMessage(null);
              void refresh();
            }}
          >
            重新读取规划状态
          </button>
        </div>
      )}
    </section>
  );
}
