type Listener = () => void;
type Register = (listener: Listener) => () => void;
type Schedule = (listener: Listener, delayMs: number) => () => void;

const changeWindowMs = 120;
const scheduleChange: Schedule = (listener, delayMs) => {
  const timer = setTimeout(listener, delayMs);
  return () => clearTimeout(timer);
};

/** Beaver change events invalidate view data; listeners read the current snapshot. */
export function createNativeChangeFeed(
  register: Register,
  schedule: Schedule = scheduleChange,
  onError: (error: unknown) => void = (error) =>
    console.error("Native change listener failed", error),
): Register {
  const subscriptions = new Set<{ listener: Listener }>();
  let stopNative: (() => void) | undefined;
  let cancelBatch: (() => void) | undefined;
  let generation = 0;

  function start() {
    const active = ++generation;
    return register(() => {
      if (active !== generation || cancelBatch) return;
      // Start a fixed window on the first event, not a trailing debounce
      // that could indefinitely postpone refresh during an active task.
      cancelBatch = schedule(() => {
        if (active !== generation) return;
        cancelBatch = undefined;
        for (const subscription of [...subscriptions]) {
          if (!subscriptions.has(subscription)) continue;
          try {
            subscription.listener();
          } catch (error) {
            onError(error);
          }
        }
      }, changeWindowMs);
    });
  }

  return (listener) => {
    const subscription = { listener };
    subscriptions.add(subscription);
    if (subscriptions.size === 1) stopNative = start();
    return () => {
      if (!subscriptions.delete(subscription) || subscriptions.size) return;
      generation++;
      cancelBatch?.();
      cancelBatch = undefined;
      stopNative?.();
      stopNative = undefined;
    };
  };
}
