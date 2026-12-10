import assert from "node:assert/strict";
import test from "node:test";
import { ObjectGenerationSession } from "../src/ui/object-preview/object-generation-session";

const key = "beaver.object-generation.v1.project";

function fixture() {
  const raw = new Map<string, string>();
  let deny = false;
  const calls: string[] = [];
  const writes: string[] = [];
  const storage = {
    getItem: (name: string) => raw.get(name) ?? null,
    setItem: (name: string, value: string) => {
      if (deny) throw new Error("Synthetic disk full");
      writes.push(name);
      raw.set(name, value);
    },
  };
  const session = (project = "project") =>
    new ObjectGenerationSession(
      project,
      async (method) => {
        calls.push(method);
        throw new Error("unexpected native call");
      },
      storage,
      "generation-fixture",
    );
  return {
    raw,
    calls,
    writes,
    session,
    setFailure: (value: boolean) => (deny = value),
  };
}

test("an edit that failed to persist can be retried locally with the exact same fields", async () => {
  const f = fixture();
  const session = f.session();
  session.edit({ name: "原模型", prompt: "旧描述" });
  const candidate = {
    ...session.getSnapshot().saved.fields,
    prompt: "本窗口的长说明".repeat(500),
    acceptance: "完整保留换行\n和尾部空格 ",
  };
  const old = f.raw.get(key);
  f.setFailure(true);
  session.edit(candidate);
  assert.equal(session.getSnapshot().unsavedEdits, true);
  assert.deepEqual(session.getSnapshot().saved.fields, candidate);
  assert.equal(session.retryDraftSave(), false);
  assert.equal(f.raw.get(key), old);
  await session.submit();
  assert.equal(session.getSnapshot().unsavedEdits, true);
  assert.deepEqual(f.calls, []);

  f.setFailure(false);
  assert.equal(session.retryDraftSave(), true);
  assert.equal(session.getSnapshot().unsavedEdits, false);
  assert.equal(f.session().getSnapshot().saved.id, "generation-fixture");
  assert.deepEqual(f.session().getSnapshot().saved.fields, candidate);
  assert.equal(session.retryDraftSave(), false);
  assert.equal(f.writes.length, 2);
  assert.deepEqual(f.calls, []);
});

test("retry cannot overwrite a newer same-project draft or read another project's fields", () => {
  const f = fixture();
  const first = f.session();
  first.edit({ prompt: "原版" });
  const peer = f.session();
  peer.edit({ prompt: "另一窗口写入" });
  const peerRaw = f.raw.get(key);
  first.edit({ prompt: "本窗口保留", acceptance: "不合并" });
  assert.equal(first.getSnapshot().unsavedEdits, true);
  assert.equal(first.retryDraftSave(), false);
  assert.match(first.getSnapshot().error, /其他窗口/);
  assert.equal(f.raw.get(key), peerRaw);
  assert.equal(first.getSnapshot().saved.fields.prompt, "本窗口保留");
  assert.equal(f.session().getSnapshot().saved.fields.prompt, "另一窗口写入");

  const other = f.session("other");
  assert.equal(other.getSnapshot().saved.fields.prompt, "");
  assert.equal(other.getSnapshot().unsavedEdits, false);
  other.edit({ prompt: "其他项目" });
  assert.equal(f.raw.get(key), peerRaw);
  assert.deepEqual(f.calls, []);
});

test("load failure is not an unsaved edit and local retry cannot replace unreadable bytes", () => {
  const f = fixture();
  f.raw.set(key, "unreadable synthetic record");
  const session = f.session();
  assert.match(session.getSnapshot().error, /无法恢复草稿/);
  assert.equal(session.getSnapshot().unsavedEdits, false);
  session.edit({ prompt: "do not replace" });
  assert.equal(session.retryDraftSave(), false);
  assert.equal(f.raw.get(key), "unreadable synthetic record");
  assert.deepEqual(f.calls, []);
  assert.deepEqual(f.writes, []);
});
