import { z } from "zod";
import type { Feature } from "../shared/types";

export interface FeatureAddIntent {
  readonly projectId: string;
  readonly featureId: string;
  readonly version: string;
}

type Pending = ReadonlyMap<string, FeatureAddIntent>;
const idle: Pending = new Map();

/** One live request per package in each project, across local view visits. */
export class FeatureAddSession {
  private projects = new Map<string, Pending>();
  private listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  snapshot(projectId: string): Pending {
    return this.projects.get(projectId) ?? idle;
  }

  begin(
    projectId: string,
    feature: Pick<Feature, "id" | "version">,
  ): FeatureAddIntent | undefined {
    const pending = this.snapshot(projectId);
    if (pending.has(feature.id)) return;
    const intent = {
      projectId,
      featureId: feature.id,
      version: feature.version,
    };
    this.update(projectId, new Map(pending).set(feature.id, intent));
    return intent;
  }

  finish(intent: FeatureAddIntent) {
    const pending = this.snapshot(intent.projectId);
    if (pending.get(intent.featureId) !== intent) return;
    const next = new Map(pending);
    next.delete(intent.featureId);
    this.update(intent.projectId, next);
  }

  private update(projectId: string, pending: Pending) {
    if (pending.size) this.projects.set(projectId, pending);
    else this.projects.delete(projectId);
    for (const listener of this.listeners) listener();
  }
}

const taskReceipt = z.object({
  id: z.string().trim().min(1),
  projectId: z.string(),
  feature: z.object({ id: z.string(), version: z.string() }),
});

export function matchesFeatureAdd(intent: FeatureAddIntent, receipt: unknown) {
  const parsed = taskReceipt.safeParse(receipt);
  return (
    parsed.success &&
    parsed.data.projectId === intent.projectId &&
    parsed.data.feature.id === intent.featureId &&
    parsed.data.feature.version === intent.version
  );
}
