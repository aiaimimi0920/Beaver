import assert from "node:assert/strict";
import test from "node:test";
import {
  currentRegistrationMessage,
  registrationStatusMessage,
} from "../src/ui/ProjectRegistrationDialog";

const path = "C:/fixture/project";
const valid = {
  projectId: "project",
  path,
  message: "目录可读，尚未检查数据库",
};

test("never shows a registration message from the previous read, path or project", () => {
  const stale = {
    projectId: valid.projectId,
    path,
    attempt: 2,
    message: "此旧消息仅适用于原检查",
  };
  const pending = "正在检查项目位置…";
  assert.equal(
    currentRegistrationMessage(undefined, "project", path, 3),
    pending,
  );
  assert.equal(currentRegistrationMessage(stale, "project", path, 3), pending);
  assert.equal(currentRegistrationMessage(stale, "other", path, 2), pending);
  assert.equal(
    currentRegistrationMessage(stale, "project", path + "2", 2),
    pending,
  );
  assert.equal(
    currentRegistrationMessage(stale, "project", path, 2),
    stale.message,
  );
});

test("same-path foreign replies and moved registrations cannot masquerade as current status", () => {
  assert.equal(
    registrationStatusMessage(valid, "project", path),
    valid.message,
  );
  assert.equal(
    registrationStatusMessage(
      { ...valid, projectId: "other" },
      "project",
      path,
    ),
    "位置检查结果与当前项目不一致，请重新检查。",
  );
  assert.equal(
    registrationStatusMessage({ ...valid, path: "C:/other" }, "project", path),
    "项目登记路径已改变，请关闭此窗口并刷新后重试。",
  );
});

test("the current read retains its concrete migration, repair or registration-conflict diagnostic", () => {
  const advisories = [
    [{ ...valid, action: "reassociate" }, "可选择新的项目目录重新关联"],
    [{ ...valid, action: "migrate" }, "需要完成项目存储迁移"],
    [{ ...valid, action: "repair_storage" }, "请修复项目存储后重试"],
    [
      { ...valid, conflictProjectId: "record-2" },
      "与项目 record-2 冲突，请先解决登记冲突",
    ],
  ] as const;
  for (const [reply, expected] of advisories)
    assert.equal(
      registrationStatusMessage(reply, "project", path),
      valid.message + "（" + expected + "）",
    );
});
