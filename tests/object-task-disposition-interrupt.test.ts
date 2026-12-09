import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { objectRecoveryDispositionRequestSchema } from "../src/shared/object-recovery";
import { ObjectTaskExecutionDialog } from "../src/ui/object-tasks/ObjectTaskExecutionDialog";
import {
  execution,
  session as executionSession,
} from "./fixtures/object-attempts";
import { verifiedView } from "./fixtures/object-recovery";

for (const choice of ["cancelAndKeep", "cancelAndRemoveWorkspace"] as const) {
  test(`${choice}: a confirmed cancellation prevents interrupt when refresh fails`, async () => {
    const view = verifiedView();
    const removed = choice === "cancelAndRemoveWorkspace";
    const expected = removed
      ? "cancelledAndWorkspaceRemoved"
      : "cancelledAndRetained";
    let disposed = false;
    const methods: string[] = [];
    const session = executionSession(async (method, input) => {
      methods.push(method);
      if (method === "objectTask.attempts") return [execution("running")];
      if (method === "objectTask.recovery") {
        if (disposed) throw new Error("offline after disposition");
        return view;
      }
      assert.equal(method, "objectTask.disposeRecovery");
      const request = objectRecoveryDispositionRequestSchema.parse(input);
      assert.equal(request.choice, choice);
      disposed = true;
      const workspace = {
        workspace: ".beaver/workspaces/run-hero",
        fineTaskId: "fine",
        attemptId: "attempt-1",
        outputFileCount: 1,
      };
      return {
        schemaVersion: 1,
        request,
        result: {
          status: expected,
          report: view.operation!.result,
          ...(removed ? { removed: workspace } : { retained: workspace }),
          taskRevision: request.target.taskRevision + 1,
          runRevision: request.target.runRevision + 1,
          planRevision: 4,
        },
      };
    });
    const render = () =>
      renderToStaticMarkup(
        createElement(ObjectTaskExecutionDialog, { session, close() {} }),
      );
    // Keep an old active-attempt snapshot in the open execution dialog.
    await session.refresh();
    assert.match(render(), />中断执行<\/button>/);
    await session.recovery.refresh();
    assert.ok(
      removed
        ? session.recovery.prepareCancelAndRemoveWorkspace()
        : session.recovery.prepareCancelAndKeep(),
    );
    assert.equal((await session.recovery.dispose())?.result?.status, expected);
    assert.equal(session.recovery.getSnapshot().view, null);
    assert.match(
      session.recovery.getSnapshot().error,
      /offline after disposition/,
    );
    const page = render();
    assert.match(page, /对象占用已释放/);
    assert.doesNotMatch(page, />中断执行<\/button>/);
    assert.equal(await session.interrupt("attempt-1"), null);
    assert.ok(!methods.includes("objectTask.interrupt"));
  });
}
