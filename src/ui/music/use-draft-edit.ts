import { useLayoutEffect, useRef, useState } from "react";
import { errorMessage } from "../notification-state";

// Forms are keyed by draft and selection. Late replies may not cross either
// boundary, including the user switching to a read-only comparison.
export function useDraftEdit() {
  const [failure, fail] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef<symbol | null>(null);
  useLayoutEffect(
    () => () => {
      pending.current = null;
    },
    [],
  );
  async function submit<T>(work: () => Promise<T>, apply: (result: T) => void) {
    if (pending.current) return;
    const request = Symbol();
    pending.current = request;
    setBusy(true);
    fail("");
    try {
      const next = await work();
      if (request === pending.current) apply(next);
    } catch (error) {
      if (request === pending.current) fail(errorMessage(error));
    } finally {
      if (request === pending.current) {
        pending.current = null;
        setBusy(false);
      }
    }
  }
  return { failure, busy, submit };
}
