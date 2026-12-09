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

type PlanningStatus =
  | "running"
  | "awaitingInput"
  | "proposed"
  | "adopted"
  | "cancelled"
  | "failed"
  | "interrupted";
type Question = {
  id: string;
  question?: string;
  recommended?: string;
  reason?: string;
};
type Session = PlanningProposalSession & {
  id: string;
  revision: number;
  status: PlanningStatus;
  questions: Question[];
  error?: string | null;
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

export function ObjectTaskPlanningPanel({
  projectId,
  state,
}: {
  projectId: string;
  state: Extract<ObjectTaskWorkspaceState, { kind: "ready" }>;
}) {
  const [goal, setGoal] = useState("");
  const [acceptance, setAcceptance] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [session, setSession] = useState<Session | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const requests = useRef({ submitting: false, reading: false, generation: 0 });
  const locked =
    Boolean(state.committedRequestId) ||
    state.operation !== "idle" ||
    Boolean(state.conflict);
  const active =
    session?.status === "running" || session?.status === "awaitingInput";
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
        setSession(result);
        setMessage((previous) => (previous === readError ? null : previous));
      }
    } catch {
      if (generation === requests.current.generation) setMessage(readError);
    } finally {
      requests.current.reading = false;
    }
  }, [projectId]);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => void refresh(), 1200);
    return () => window.clearInterval(timer);
  }, [active, refresh]);
  const run = async (
    operation: () => Promise<Session>,
    settled?: (next: Session) => void,
  ) => {
    if (requests.current.submitting) return;
    requests.current.submitting = true;
    requests.current.generation++;
    setSubmitting(true);
    try {
      setMessage(null);
      const next = await operation();
      setSession(next);
      settled?.(next);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    } finally {
      requests.current.submitting = false;
      setSubmitting(false);
    }
  };
  const start = () =>
    run(
      () =>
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
      () => setAnswers({}),
    );
  const answer = () => {
    if (!session) return;
    return run(() =>
      call<Session>("objectTaskPlanning.answer", {
        projectId,
        sessionId: session.id,
        requestId: id(),
        expectedRevision: session.revision,
        answers,
      }),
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
          setAnswers({});
        }
      },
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
            disabled={!goal.trim() || state.dirty || locked || submitting}
            onClick={() => void start()}
          >
            开始规划
          </button>
        </>
      )}
      {session && <p role="status">{statusLabels[session.status]}</p>}
      {session?.questions.map((question) => (
        <label key={question.id}>
          {question.question ?? question.id}
          <textarea
            value={answers[question.id] ?? ""}
            onChange={(event) =>
              setAnswers((current) => ({
                ...current,
                [question.id]: event.target.value,
              }))
            }
          />
        </label>
      ))}
      {session?.status === "awaitingInput" && (
        <button disabled={locked || submitting} onClick={() => void answer()}>
          提交回答
        </button>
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
      {message && (
        <div role="alert">
          <p>{message}</p>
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
