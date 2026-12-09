import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ObjectTaskManagementDetails } from "../src/ui/object-tasks/ObjectTaskManagementDetails";

test("the normal collapsed management view does not render any action rows", () => {
  let work = 0;
  function ManagementTree() {
    work++;
    return createElement("button", {}, "修订定义");
  }
  const html = renderToStaticMarkup(
    createElement(ObjectTaskManagementDetails, {
      children: createElement(ManagementTree),
    }),
  );
  assert.equal(work, 0);
  assert.equal(
    html,
    "<details><summary>管理任务：派发、修订与取消</summary></details>",
  );
});
