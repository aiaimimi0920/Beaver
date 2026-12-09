import { useEffect, useMemo, useSyncExternalStore } from "react";
import { call } from "../api";
import {
  catalogIdle,
  catalogLoading,
  ObjectCatalogSearch,
  viewObjectCatalog,
} from "./object-catalog-search";
export type { ObjectCatalogRecord } from "../../shared/object-catalog";

const emptySubscribe = () => () => {};
const loadingSnapshot = () => catalogLoading;

export function useObjectCatalog(
  projectId: string | undefined,
  query: string,
  reload = 0,
  enabled = true,
) {
  const scope = useMemo(
    () =>
      enabled && projectId ? new ObjectCatalogSearch(projectId, call) : null,
    [enabled, projectId, reload],
  );
  const search = query.trim();
  const read = useSyncExternalStore(
    scope?.subscribe ?? emptySubscribe,
    scope?.getSnapshot ?? loadingSnapshot,
    loadingSnapshot,
  );
  useEffect(() => {
    scope?.search(search);
    return scope?.cancel;
  }, [scope, search]);
  return scope ? viewObjectCatalog(read, search) : catalogIdle;
}
