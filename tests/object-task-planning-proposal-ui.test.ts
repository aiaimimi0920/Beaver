import assert from "node:assert/strict";
import test from "node:test";
import { Children, isValidElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { objectTaskDraftSchema } from "../src/shared/object-tasks";
import {
  ObjectTaskPlanningProposal,
  type PlanningProposalSession,
} from "../src/ui/object-tasks/ObjectTaskPlanningProposal";
import { workspaceFromRemote } from "../src/ui/object-tasks/object-task-workspace-state";
import { objectTaskSnapshot } from "./fixtures/object-tasks";

function fixture() {
  const saved = objectTaskDraftSchema.parse({
    id: "object-task-plan",
    projectId: "p",
    revision: 3,
    planRevision: 1,
    plan: {
      tasks: [
        {
          id: "draft-step",
          granularity: "coarse",
          title: "已保存的人工任务",
          prompt: "保留这份任务",
          acceptance: "",
        },
      ],
    },
  });
  const state = workspaceFromRemote(objectTaskSnapshot(), saved);
  assert.equal(state.kind, "ready");
  const session: PlanningProposalSession = {
    input: {
      goal: "做一关可游玩的新手关",
      acceptance: "关卡可通关",
      expectedDraftRevision: 3,
      expectedPlanRevision: 1,
    },
    proposal: {
      objects: [{ id: "switch", name: "机关", category: "场景" }],
      tasks: [
        {
          id: "switch-plan",
          granularity: "medium",
          title: "制作新手机关",
          prompt: "让机关成为新手引导的一部分",
          acceptance: "用户可以操作",
          objectId: "switch",
          parentTaskId: "coarse",
        },
        {
          id: "switch-stage",
          granularity: "fine",
          title: "制作机关触发",
          prompt: "在关卡入口放置按钮",
          acceptance: "<script>fixture</script>",
          requirement: "optional",
          objectId: "switch",
          parentTaskId: "switch-plan",
          stageId: "trigger",
          dependsOn: ["draft-step"],
        },
      ],
      assumptions: [
        {
          id: "decision-one-room",
          statement: "只使用一个房间",
          basis: "当前验证重点是机关交互",
          source: "automatic",
          sourceDetail: "planning:session/decision:one-room",
        },
      ],
    },
  };
  const actions: string[] = [];
  return {
    props: {
      session,
      state,
      submitting: false,
      onAdopt: () => actions.push("adopt"),
      onDiscard: () => actions.push("cancel"),
    },
    actions,
  };
}

function button(tree: ReactNode, label: string) {
  let found: { disabled?: boolean; onClick: () => void } | undefined;
  const visit = (node: ReactNode) => {
    Children.forEach(node, (child) => {
      if (
        !isValidElement<{
          children: ReactNode;
          disabled?: boolean;
          onClick: () => void;
        }>(child)
      )
        return;
      if (child.type === "button" && child.props.children === label)
        found = child.props;
      visit(child.props.children);
    });
  };
  visit(tree);
  assert.ok(found, `Missing button: ${label}`);
  return found;
}

test("the review shows proposed work and its relationships before optional adoption", () => {
  const { props, actions } = fixture();
  const view = ObjectTaskPlanningProposal(props);
  const html = renderToStaticMarkup(view);
  for (const text of [
    "做一关可游玩的新手关",
    "关卡可通关",
    "机关（场景）",
    "制作机关触发",
    "可选",
    "在关卡入口放置按钮",
    "父任务：制作新手机关",
    "依赖：已保存的人工任务",
    "只使用一个房间",
    "自动补充",
    "当前验证重点是机关交互",
    "不提交任务，也不开始执行",
  ]) {
    assert.ok(html.includes(text), text);
  }
  assert.match(html, /&lt;script&gt;fixture&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>/);
  assert.deepEqual(actions, []);
  const adopt = button(view, "采纳提案到草稿");
  assert.equal(adopt.disabled, false);
  adopt.onClick();
  assert.deepEqual(actions, ["adopt"]);
});

test("a stale but reviewable proposal can be discarded without adopting or changing the draft", () => {
  const { props, actions } = fixture();
  const state = { ...props.state, draftRevision: 4 };
  const view = ObjectTaskPlanningProposal({ ...props, state });
  const html = renderToStaticMarkup(view);
  assert.match(html, /草稿或计划版本已变化/);
  assert.match(html, /制作机关触发/);
  const adopt = button(view, "采纳提案到草稿");
  assert.equal(adopt.disabled, true);
  adopt.onClick();
  assert.deepEqual(actions, []);
  const discard = button(view, "放弃这份提案");
  assert.equal(discard.disabled, false);
  discard.onClick();
  assert.deepEqual(actions, ["cancel"]);
  assert.deepEqual(state.plan, props.state.savedPlan);
});

test("unreadable content and retained local changes do not become adoptable", () => {
  const { props } = fixture();
  const localChanges = ObjectTaskPlanningProposal({
    ...props,
    state: { ...props.state, dirty: true },
  });
  assert.match(renderToStaticMarkup(localChanges), /未保存的草稿修改/);
  assert.equal(button(localChanges, "采纳提案到草稿").disabled, true);
  const unreadable = ObjectTaskPlanningProposal({
    ...props,
    session: { ...props.session, proposal: { tasks: [{ id: "task" }] } },
  });
  assert.match(renderToStaticMarkup(unreadable), /无法读取这份提案/);
  assert.equal(button(unreadable, "采纳提案到草稿").disabled, true);
  assert.equal(button(unreadable, "放弃这份提案").disabled, false);
});

test("the server can report a conflict before the workspace reloads", () => {
  const { props, actions } = fixture();
  const view = ObjectTaskPlanningProposal({
    ...props,
    session: {
      ...props.session,
      conflict: "OBJECT_TASK_PLAN_REVISION_CONFLICT",
    },
  });
  assert.match(renderToStaticMarkup(view), /草稿或计划版本已变化/);
  assert.equal(button(view, "采纳提案到草稿").disabled, true);
  assert.equal(button(view, "放弃这份提案").disabled, false);
  const pending = ObjectTaskPlanningProposal({ ...props, submitting: true });
  assert.equal(button(pending, "采纳提案到草稿").disabled, true);
  button(pending, "放弃这份提案").onClick();
  assert.deepEqual(actions, []);
});
