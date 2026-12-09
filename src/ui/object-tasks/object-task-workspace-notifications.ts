/** Coalesce invalidations without superseding an explicit workspace operation. */
export function workspaceNotifications(
  canRefresh: () => boolean,
  refresh: () => Promise<boolean>,
) {
  let pending = false;
  let reading = false;

  async function drain() {
    if (!pending || reading || !canRefresh()) return;
    pending = false;
    reading = true;
    try {
      await refresh();
    } finally {
      reading = false;
      stateChanged();
    }
  }

  function stateChanged() {
    // Let a mutation complete its synchronous receipt/state handling first.
    if (pending) queueMicrotask(() => void drain());
  }

  return {
    notified: () => {
      pending = true;
      return drain();
    },
    stateChanged,
    cancel: () => {
      pending = false;
    },
  };
}
