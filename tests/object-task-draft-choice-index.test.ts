import assert from "node:assert/strict";
import test from "node:test";
import type {
  ObjectTaskProposal,
  ObjectTaskSnapshot,
} from "../src/shared/object-tasks";
import {
  draftParentChoices,
  unavailableDraftParent,
} from "../src/ui/object-tasks/object-task-draft-choices";

type Level = ObjectTaskProposal["granularity"];
type Status = ObjectTaskSnapshot["tasks"][number]["status"];

function draft(id: string, granularity: Level, title = id) {
  return { id, granularity, title };
}

function committed(id: string, granularity: Level, status: Status) {
  return { ...draft(id, granularity), status };
}

test("native parent choices follow layer, current plan order and eligible committed order", () => {
  const choices = draftParentChoices(
    [
      draft("c-first", "coarse", "First local"),
      draft("shared", "coarse", "Local wins"),
      draft("cancelled-local", "coarse"),
      draft("m-first", "medium"),
      draft("m-shared", "medium", "Medium local wins"),
      draft("fine-is-not-parent", "fine"),
      draft("c-last", "coarse", ""), // An unfinished draft displays its ID.
    ],
    [
      committed("coarse-remote", "coarse", "planned"),
      committed("cancelled-local", "coarse", "cancelled"),
      committed("shared", "coarse", "planned"),
      committed("m-first", "medium", "running"),
      committed("wrong-status", "coarse", "accepted"),
      committed("m-shared", "medium", "planned"),
      committed("medium-remote", "medium", "planned"),
      committed("fine-remote", "fine", "planned"),
      committed("later-coarse", "coarse", "planned"),
    ],
  );
  assert.deepEqual(choices.byChild.coarse.options, []);
  assert.deepEqual(choices.byChild.medium.options, [
    { id: "c-first", title: "First local" },
    { id: "shared", title: "Local wins" },
    { id: "c-last", title: "" },
    { id: "coarse-remote", title: "coarse-remote（已提交）" },
    { id: "later-coarse", title: "later-coarse（已提交）" },
  ]);
  assert.deepEqual(choices.byChild.fine.options, [
    { id: "m-first", title: "m-first" },
    { id: "m-shared", title: "Medium local wins" },
    { id: "medium-remote", title: "medium-remote（已提交）" },
  ]);
  assert.equal(
    unavailableDraftParent(choices, {
      granularity: "medium",
      parentTaskId: "coarse-remote",
    }),
    null,
  );
  assert.deepEqual(
    unavailableDraftParent(choices, {
      granularity: "medium",
      parentTaskId: "cancelled-local",
    }),
    { id: "cancelled-local", title: "cancelled-local（已撤销，请更换父任务）" },
  );
  assert.deepEqual(
    unavailableDraftParent(choices, {
      granularity: "fine",
      parentTaskId: "coarse-remote",
    }),
    { id: "coarse-remote", title: "coarse-remote（不可用，请更换父任务）" },
  );
  assert.equal(
    unavailableDraftParent(choices, {
      granularity: "coarse",
      parentTaskId: null,
    }),
    null,
  );
});

test("choices see latest status and labels even when backing arrays are reused", () => {
  const planned = [draft("local", "coarse", "Original")];
  const remote = [committed("remote", "coarse", "planned")];
  const target = { granularity: "medium" as const, parentTaskId: "remote" };
  assert.equal(
    unavailableDraftParent(draftParentChoices(planned, remote), target),
    null,
  );
  planned[0]!.title = "Renamed";
  remote[0]!.status = "cancelled";
  const changed = draftParentChoices(planned, remote);
  assert.deepEqual(changed.byChild.medium.options, [
    { id: "local", title: "Renamed" },
  ]);
  assert.deepEqual(unavailableDraftParent(changed, target), {
    id: "remote",
    title: "remote（已撤销，请更换父任务）",
  });
  assert.deepEqual(unavailableDraftParent(draftParentChoices([], []), target), {
    id: "remote",
    title: "remote（不可用，请更换父任务）",
  });
});

test("building options and checking every row visit each backing task list only once", () => {
  const planned = Array.from({ length: 180 }, (_, i) =>
    draft("planned-" + i, i < 30 ? "coarse" : i < 110 ? "medium" : "fine"),
  );
  const remote = Array.from({ length: 240 }, (_, i) =>
    committed("remote-" + i, i < 160 ? "coarse" : "medium", "planned"),
  );
  let plannedVisits = 0;
  let remoteVisits = 0;
  function measured<T>(items: T[], visit: () => void) {
    return new Proxy(items, {
      get(target, property, receiver) {
        if (typeof property === "string" && /^\d+$/.test(property)) visit();
        return Reflect.get(target, property, receiver);
      },
    });
  }
  const choices = draftParentChoices(
    measured(planned, () => plannedVisits++),
    measured(remote, () => remoteVisits++),
  );
  for (const item of planned) {
    const id = item.granularity === "fine" ? "remote-200" : "remote-0";
    const unavailable = unavailableDraftParent(choices, {
      granularity: item.granularity,
      parentTaskId: id,
    });
    assert.equal(
      unavailable?.id ?? null,
      item.granularity === "coarse" ? id : null,
    );
  }
  assert.equal(plannedVisits, planned.length);
  assert.equal(remoteVisits, remote.length);
});
