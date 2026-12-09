import assert from "node:assert/strict";
import test from "node:test";
import {
  matchesDelegationReceipt,
  readTaskConversationDraft,
} from "../src/ui/task-conversation-drafts";

test("legacy conversation drafts recover as conversation text, never prefill a child", () => {
  const old = {
    text: "  旧的父任务对话🌲\n",
    answers: { location: "第二个场景" },
    pendingId: "question-1",
    automatic: ["location"],
  };
  assert.deepEqual(readTaskConversationDraft(JSON.stringify(old)), {
    ...old,
    delegateText: "",
  });
  assert.equal(readTaskConversationDraft(null).delegateText, "");
});

test("the restored child draft and parent note keep independent exact bytes", () => {
  const draft = {
    text: "继续旧任务\n",
    delegateText: "  新子任务🌲\r\n",
    answers: { color: "蓝色" },
  };
  assert.deepEqual(readTaskConversationDraft(JSON.stringify(draft)), draft);
});

test("only a child receipt explicitly scoped to this parent and project may clear its draft", () => {
  const origin = { id: "parent", projectId: "p" };
  const receipt = {
    id: "child",
    parentTaskId: "parent",
    projectId: "p",
    relation: "child",
  };
  assert.equal(matchesDelegationReceipt(receipt, origin), true);
  for (const wrong of [
    null,
    { ...receipt, id: "" },
    { ...receipt, id: origin.id },
    { ...receipt, projectId: "foreign" },
    { ...receipt, parentTaskId: "other" },
    { ...receipt, relation: "followup" },
  ])
    assert.equal(matchesDelegationReceipt(wrong, origin), false);
});
