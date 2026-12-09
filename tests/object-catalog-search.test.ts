import assert from "node:assert/strict";
import test from "node:test";
import {
  ObjectCatalogSearch,
  viewObjectCatalog,
} from "../src/ui/object-preview/object-catalog-search";

const flush = () => new Promise<void>((resolve) => setImmediate(resolve));
const entry = (projectId: string, id: string) => ({
  projectId,
  id,
  name: id,
  components: [],
  files: [],
  references: [],
  versions: [],
});

type Request = { projectId: string; query?: string };
function script(project = "p") {
  const scheduled = new Set<() => void>();
  const reads: {
    method: string;
    request: Request;
    resolve: (value: unknown) => void;
    reject: (error: Error) => void;
  }[] = [];
  const call = (method: string, input: unknown) =>
    new Promise((resolve, reject) =>
      reads.push({ method, request: input as Request, resolve, reject }),
    );
  const issue = (work: () => void) => {
    scheduled.add(work);
    return () => {
      scheduled.delete(work);
    };
  };
  const session = new ObjectCatalogSearch(project, call, issue);
  return {
    reads,
    call,
    session,
    settleSearch: () => {
      for (const work of scheduled) {
        scheduled.delete(work);
        work();
      }
    },
    view: (query: string) => viewObjectCatalog(session.getSnapshot(), query),
  };
}

test("rapid search keeps just the prior view provisional and sends one final exact query", async () => {
  const { session, reads, settleSearch, view } = script();
  session.search("");
  assert.deepEqual(
    reads.map(({ request }) => request),
    [{ projectId: "p", query: undefined }],
  );
  reads[0]!.resolve([entry("p", "bridge"), entry("p", "lantern")]);
  await flush();
  const original = view("");
  assert.equal(original.kind, "ready");
  for (const term of ["L", "LA", "LAN", "LANTERN"]) {
    const pending = view(term);
    assert.equal(pending.kind, "searching");
    assert.equal(pending.objects, original.objects);
    assert.equal(pending.query, "");
    session.search(term);
  }
  assert.equal(reads.length, 1);
  settleSearch();
  assert.deepEqual(
    reads.map(({ method, request }) => [method, request]),
    [
      ["object.list", { projectId: "p", query: undefined }],
      ["object.list", { projectId: "p", query: "LANTERN" }],
    ],
  );
  reads[1]!.resolve([entry("p", "lantern")]);
  await flush();
  const found = view("LANTERN");
  assert.equal(found.kind, "ready");
  assert.deepEqual(
    found.objects.map((item) => item.id),
    ["lantern"],
  );
  session.search("");
  settleSearch();
  assert.deepEqual(reads[2]!.request, { projectId: "p", query: undefined });
  reads[2]!.resolve([entry("p", "new")]);
  await flush();
  const cleared = view("");
  assert.equal(cleared.kind, "ready");
  assert.equal(cleared.objects[0]?.id, "new");
});

test("late obsolete results and errors cannot replace the exact newest search", async () => {
  const { session, reads, settleSearch, view } = script();
  session.search("");
  session.search("old");
  settleSearch();
  session.search("new");
  settleSearch();
  reads[2]!.resolve([entry("p", "new")]);
  await flush();
  const exact = view("new");
  assert.equal(exact.kind, "ready");
  reads[0]!.resolve([entry("p", "wrong")]);
  reads[1]!.reject(new Error("OBSOLETE_FAILURE"));
  await flush();
  assert.equal(view("new"), exact);
});

test("revert to the exact accepted query drops outstanding searches without duplicate reads", async () => {
  const { session, reads, settleSearch, view } = script();
  session.search("灯笼");
  reads[0]!.resolve([entry("p", "lantern")]);
  await flush();
  const old = view("灯笼");
  session.search("灯");
  assert.equal(view("灯").kind, "searching");
  session.search("灯笼");
  settleSearch();
  assert.equal(view("灯笼"), old);
  assert.equal(reads.length, 1);
});

test("leaving scope cancels queued and ignores in-flight reads; fresh project or refresh must read again", async () => {
  const { session, reads, settleSearch, view, call } = script();
  session.search("term");
  session.search("queued");
  session.cancel();
  settleSearch();
  assert.equal(reads.length, 1);
  const other = new ObjectCatalogSearch("q", call);
  other.search("term");
  reads[0]!.resolve([entry("p", "same-id")]);
  reads[1]!.resolve([entry("q", "same-id")]);
  await flush();
  assert.equal(view("term").kind, "loading");
  const previous = other.getSnapshot();
  assert.equal(previous.kind, "ready");
  assert.equal(previous.objects[0]?.projectId, "q");
  const refresh = new ObjectCatalogSearch("q", call);
  refresh.search("term");
  assert.equal(refresh.getSnapshot().kind, "loading");
  assert.deepEqual(reads[2]!.request, { projectId: "q", query: "term" });
  reads[2]!.resolve([entry("q", "changed")]);
  await flush();
  const refreshed = refresh.getSnapshot();
  assert.equal(refreshed.kind, "ready");
  assert.equal(refreshed.objects[0]?.id, "changed");
});

test("a real refusal or foreign catalog removes old actions; a fresh retry can recover", async () => {
  const { session, reads, settleSearch, view, call } = script();
  session.search("");
  reads[0]!.resolve([entry("p", "old")]);
  await flush();
  session.search("target");
  settleSearch();
  reads[1]!.reject(new Error("AUTHORITY_UNAVAILABLE"));
  await flush();
  assert.deepEqual(view("target"), {
    kind: "error",
    query: "target",
    message: "AUTHORITY_UNAVAILABLE",
  });
  const retry = new ObjectCatalogSearch("p", call);
  retry.search("target");
  reads[2]!.resolve([entry("q", "wrong")]);
  await flush();
  const invalid = retry.getSnapshot();
  assert.equal(invalid.kind, "error");
  assert.match(invalid.message, /当前项目/);
  retry.search("target");
  assert.equal(retry.getSnapshot().kind, "loading");
});
