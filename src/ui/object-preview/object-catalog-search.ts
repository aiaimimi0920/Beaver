import {
  parseObjectCatalog,
  type ObjectCatalogRecord,
} from "../../shared/object-catalog";

type Pending = { kind: "loading" };
type Ready = {
  kind: "ready";
  query: string;
  objects: ObjectCatalogRecord[];
};
type Failed = { kind: "error"; query: string; message: string };
type CatalogRead = Pending | Ready | Failed;
export type ObjectCatalogQuery =
  | CatalogRead
  | { kind: "idle" }
  | { kind: "searching"; query: string; objects: ObjectCatalogRecord[] };

type Read = (method: string, input: unknown) => Promise<unknown>;
type Schedule = (work: () => void) => () => void;
const SEARCH_DELAY_MS = 175;
const trailingSearch: Schedule = (work) => {
  const timer = setTimeout(work, SEARCH_DELAY_MS);
  return () => clearTimeout(timer);
};

export const catalogLoading: Pending = { kind: "loading" };
export const catalogIdle: ObjectCatalogQuery = { kind: "idle" };

/** Each session owns just one result, and only for this project/refresh scope. */
export class ObjectCatalogSearch {
  private snapshot: CatalogRead = catalogLoading;
  private listeners = new Set<() => void>();
  private generation = 0;
  private began = false;
  private stopScheduled: (() => void) | undefined;

  constructor(
    readonly projectId: string,
    private readonly call: Read,
    private readonly schedule: Schedule = trailingSearch,
  ) {}

  getSnapshot = () => this.snapshot;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  cancel = () => {
    this.generation++;
    this.stopScheduled?.();
    this.stopScheduled = undefined;
  };

  search = (query: string) => {
    this.cancel();
    if (this.snapshot.kind === "ready" && this.snapshot.query === query) return;
    if (this.snapshot.kind === "error") this.set(catalogLoading);
    const generation = this.generation;
    const issue = () => {
      if (generation !== this.generation) return;
      this.stopScheduled = undefined;
      void this.read(query, generation);
    };
    if (this.began) this.stopScheduled = this.schedule(issue);
    else {
      this.began = true;
      issue();
    }
  };

  private set(snapshot: CatalogRead) {
    this.snapshot = snapshot;
    this.listeners.forEach((listener) => listener());
  }

  private async read(query: string, generation: number) {
    try {
      const value = await this.call("object.list", {
        projectId: this.projectId,
        query: query || undefined,
      });
      if (generation !== this.generation) return;
      this.set({
        kind: "ready",
        query,
        objects: parseObjectCatalog(value, this.projectId),
      });
    } catch (error: unknown) {
      if (generation !== this.generation) return;
      this.set({
        kind: "error",
        query,
        message: error instanceof Error ? error.message : String(error),
      });
    }
  }
}

export function viewObjectCatalog(
  state: CatalogRead,
  requested: string,
): ObjectCatalogQuery {
  if (state.kind === "loading" || state.query === requested) return state;
  if (state.kind === "error") return catalogLoading;
  return { ...state, kind: "searching" };
}
