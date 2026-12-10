import type { SourceReference } from "./flow";

export function validationSourceReferences(
  flow: readonly SourceReference[] | undefined,
  capture: readonly SourceReference[] | undefined,
): SourceReference[] {
  const unique = new Set<string>();
  const output: SourceReference[] = [];
  for (const references of [flow, capture]) {
    if (!references) continue;
    for (const reference of references) {
      // Preserve the exact saved JSON identity and flow-before-capture order.
      const key = JSON.stringify(reference);
      if (unique.has(key)) continue;
      unique.add(key);
      output.push(reference);
    }
  }
  return output;
}
