import type { FileSnapshot } from "../../shared/object-import";

export const importFilePageSize = 40;

const pathText = (value: string) => value.toLowerCase().replaceAll("\\", "/");

export function filterImportFiles(
  files: readonly FileSnapshot[],
  query: string,
): readonly FileSnapshot[] {
  const search = pathText(query.trim());
  if (!search) return files;
  return files.filter(
    (file) =>
      pathText(file.relativePath).includes(search) ||
      pathText(file.path).includes(search),
  );
}

export function importFilePage(
  files: readonly FileSnapshot[],
  requestedPage: number,
) {
  const pages = Math.max(1, Math.ceil(files.length / importFilePageSize));
  const page = Math.min(Math.max(0, requestedPage), pages - 1);
  const start = page * importFilePageSize;
  const end = Math.min(start + importFilePageSize, files.length);
  return {
    page,
    pages,
    start,
    end,
    files: files.slice(start, end),
  };
}

export function indexImportFileGroups<
  Group extends { readonly paths: readonly string[] },
>(groups: readonly Group[]) {
  const membership = new Map<string, Group>();
  for (const group of groups)
    for (const path of group.paths)
      if (!membership.has(path)) membership.set(path, group);
  return membership;
}
