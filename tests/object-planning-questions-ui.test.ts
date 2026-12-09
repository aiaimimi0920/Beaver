import assert from "node:assert/strict";
import test from "node:test";
import {
  Children,
  isValidElement,
  type ChangeEvent,
  type ReactNode,
} from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ObjectPlanningQuestions } from "../src/ui/object-tasks/ObjectPlanningQuestions";
import {
  clarificationAnswers,
  clarificationScope,
  clarificationText,
  editClarificationDraft,
  emptyClarificationDraft,
  retainClarificationDraft,
  type PlanningQuestion,
} from "../src/ui/object-tasks/planning-clarification";

const first: PlanningQuestion = {
  id: "strategy",
  question: "请选择本次修复方式",
  options: [
    { label: "保持原分面", description: "保留绑定，只调整顶点 <fixture>" },
    { label: "局部重拓扑", description: "重建眼环并转移权重" },
  ],
  recommended: "保持原分面",
  reason: "可复用现有表情绑定",
  importance: 90,
};

type Control = {
  children?: ReactNode;
  type?: string;
  value?: string;
  onClick?: () => void;
  onChange?: (event: ChangeEvent<HTMLTextAreaElement>) => void;
};

function controls(tree: ReactNode, tag: "button" | "textarea"): Control[] {
  const result: Control[] = [];
  const walk = (node: ReactNode) => {
    Children.forEach(node, (child) => {
      if (!isValidElement<Control>(child)) return;
      if (child.type === tag) result.push(child.props);
      walk(child.props.children);
    });
  };
  walk(tree);
  return result;
}

function fixture(initial: PlanningQuestion = first) {
  const session = (question: PlanningQuestion, roundId: string) =>
    clarificationScope("p", {
      id: "session",
      projectId: "p",
      roundId,
      status: "awaitingInput",
      questions: [question],
    })!;
  let scope = session(initial, "round-1");
  let draft = emptyClarificationDraft;
  const edits: string[] = [];
  return {
    render: () =>
      ObjectPlanningQuestions({
        questions: scope.questions,
        answerFor: (q) => clarificationText(draft, scope, q),
        onAnswer: (q, text) => {
          edits.push(text);
          draft = editClarificationDraft(draft, scope, q, text);
        },
      }),
    payload: () => clarificationAnswers(draft, scope),
    edits,
    next(question: PlanningQuestion) {
      scope = session(question, "round-2");
      draft = retainClarificationDraft(draft, scope);
    },
  };
}

test("planner question shows choices, exact tradeoffs and recommendation without changing the draft", () => {
  const f = fixture();
  const view = f.render();
  const html = renderToStaticMarkup(view);
  assert.match(html, /<legend>请选择本次修复方式<\/legend>/);
  assert.match(html, /保持原分面/);
  assert.match(html, /局部重拓扑/);
  assert.match(html, /保留绑定，只调整顶点 &lt;fixture&gt;/);
  assert.match(html, /重建眼环并转移权重/);
  assert.match(html, /推荐理由/);
  assert.match(html, /可复用现有表情绑定/);
  assert.doesNotMatch(html, /<fixture>/);
  assert.match(html, /回答（也可自行填写）/);
  assert.equal(controls(view, "textarea")[0]?.value, "");
  assert.equal(f.payload(), null);
  assert.deepEqual(f.edits, []);
});

test("native choice buttons change only the editable answer, and a reused ID starts an independent round", () => {
  const f = fixture();
  const choices = controls(f.render(), "button");
  // Native buttons support Enter/Space activation and never submit a form.
  assert.equal(choices.length, 2);
  assert.ok(choices.every((button) => button.type === "button"));
  assert.equal(choices[1]!.children, "局部重拓扑");
  choices[1]!.onClick!();
  assert.equal(controls(f.render(), "textarea")[0]?.value, "局部重拓扑");
  assert.deepEqual(f.payload(), { strategy: "局部重拓扑" });
  const custom = "只重建左眼，其余不要动";
  controls(f.render(), "textarea")[0]!.onChange!({
    currentTarget: { value: custom },
  } as ChangeEvent<HTMLTextAreaElement>);
  assert.deepEqual(f.payload(), { strategy: custom });
  assert.deepEqual(f.edits, ["局部重拓扑", custom]);

  f.next({
    ...first,
    options: [{ label: "新的处理方式", description: "第二次提问" }],
    recommended: "新的处理方式",
    reason: "",
  });
  assert.equal(controls(f.render(), "textarea")[0]?.value, "");
  assert.equal(f.payload(), null);
  assert.equal(controls(f.render(), "button")[0]?.children, "新的处理方式");
  controls(f.render(), "button")[0]!.onClick!();
  assert.deepEqual(f.payload(), { strategy: "新的处理方式" });
});

test("free-text legacy questions are still answerable without options or defaults", () => {
  const f = fixture({ id: "free", question: "还要保留什么？" });
  const view = f.render();
  assert.equal(controls(view, "button").length, 0);
  assert.equal(controls(view, "textarea").length, 1);
  assert.equal(f.payload(), null);
});
