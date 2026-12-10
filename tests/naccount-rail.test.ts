import assert from "node:assert/strict";
import { test } from "node:test";
import { accountAction } from "../src/ui/naccount-types";

test("the account rail offers the appropriate action for each native state", () => {
  assert.equal(accountAction("signedOut")?.action, "start");
  assert.equal(accountAction("failed")?.action, "start");
  assert.equal(accountAction("pending")?.action, "cancel");
  assert.equal(accountAction("signedIn")?.action, "logout");
  assert.equal(accountAction("unconfigured"), null);
});
