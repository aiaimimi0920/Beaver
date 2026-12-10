// A tab name can repeat after navigating away and back. Keep the visit distinct.
export function assetReferenceTabVisits() {
  let current = Symbol();
  return {
    capture: () => current,
    navigated: () => {
      current = Symbol();
    },
    matches: (visit: symbol) => visit === current,
  };
}
