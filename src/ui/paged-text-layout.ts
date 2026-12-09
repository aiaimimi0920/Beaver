import { paginateText } from "../shared/pagination";

interface PagedTextLayout {
  text: string;
  columns: number;
  rows: number;
  pages: readonly string[];
}

export function layoutPagedText(
  text: string,
  columns: number,
  rows: number,
  previous?: PagedTextLayout,
): PagedTextLayout {
  if (
    previous &&
    Object.is(previous.columns, columns) &&
    Object.is(previous.rows, rows)
  ) {
    if (previous.text === text) return previous;
    if (previous.pages.length > 1 && text.startsWith(previous.text)) {
      const last = previous.pages.at(-1) ?? "";
      const tail = text.slice(previous.text.length - last.length);
      // Re-read the last page as well as the suffix: its ending line may
      // still wrap, or an appended low surrogate may complete its last point.
      return {
        text,
        columns,
        rows,
        pages: previous.pages
          .slice(0, -1)
          .concat(paginateText(tail, columns, rows)),
      };
    }
  }
  return { text, columns, rows, pages: paginateText(text, columns, rows) };
}
