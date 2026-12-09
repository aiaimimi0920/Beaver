import { paginateText } from "../shared/pagination";

export type EditorSelection = {
  start: number;
  end: number;
  direction: "forward" | "backward" | "none";
};

export type EditorPage = { start: number; end: number; text: string };

export function editorPages(value: string, columns: number): EditorPage[] {
  let offset = 0;
  return paginateText(value, columns, 2).map((text) => {
    const start = offset;
    offset += text.length;
    return { start, end: offset, text };
  });
}

export function editorPageAt(
  pages: readonly EditorPage[],
  offset: number,
): number {
  // At an exact boundary pick the start of the next page, except at EOF.
  return Math.max(
    0,
    pages.findLastIndex((page) => page.start <= offset),
  );
}

export const editorDisplayText = (text: string) => text.replace(/\r\n?/g, "\n");

// A textarea exposes normalized LF offsets. Translate only when an existing
// Windows draft actually contains carriage returns.
function sourceOffset(text: string, displayedOffset: number): number {
  if (!text.includes("\r")) return displayedOffset;
  let source = 0;
  for (
    let displayed = 0;
    source < text.length && displayed < displayedOffset;
    displayed++
  ) {
    if (text[source] === "\r" && text[source + 1] === "\n") source++;
    source++;
  }
  return source;
}
function displayOffset(text: string, rawOffset: number): number {
  return text.includes("\r")
    ? editorDisplayText(text.slice(0, rawOffset)).length
    : rawOffset;
}

export function selectionFromDisplay(
  page: EditorPage,
  selection: EditorSelection,
): EditorSelection {
  return {
    start: page.start + sourceOffset(page.text, selection.start),
    end: page.start + sourceOffset(page.text, selection.end),
    direction: selection.direction,
  };
}

export function sourceTextAfterInput(
  page: EditorPage,
  displayed: string,
): string {
  if (!page.text.includes("\r")) return displayed;
  const before = editorDisplayText(page.text);
  let prefix = 0;
  while (
    prefix < before.length &&
    prefix < displayed.length &&
    before[prefix] === displayed[prefix]
  )
    prefix++;
  let oldEnd = before.length;
  let newEnd = displayed.length;
  while (
    oldEnd > prefix &&
    newEnd > prefix &&
    before[oldEnd - 1] === displayed[newEnd - 1]
  ) {
    oldEnd--;
    newEnd--;
  }
  // Keep exact untouched line endings, not the textarea's normalized copy.
  return (
    page.text.slice(0, sourceOffset(page.text, prefix)) +
    displayed.slice(prefix, newEnd) +
    page.text.slice(sourceOffset(page.text, oldEnd))
  );
}

export const selectionFocus = ({ start, end, direction }: EditorSelection) =>
  direction === "backward" ? start : end;

function safeOffset(text: string, position: number, forward: boolean) {
  const offset = Math.min(text.length, Math.max(0, position));
  const left = text.charCodeAt(offset - 1);
  const right = text.charCodeAt(offset);
  return left >= 0xd800 && left <= 0xdbff && right >= 0xdc00 && right <= 0xdfff
    ? offset + (forward ? 1 : -1)
    : offset;
}

export function selectionInPage(
  page: EditorPage,
  selection: EditorSelection,
): EditorSelection {
  const { start, end, direction } = selection;
  // A page-local textarea cannot display a range that crosses a page boundary
  // after reflow. Keep the original active endpoint instead of editing unseen text.
  if (start === end || start < page.start || end > page.end) {
    const caret = safeOffset(
      page.text,
      selectionFocus(selection) - page.start,
      direction !== "backward",
    );
    const displayed = displayOffset(page.text, caret);
    return { start: displayed, end: displayed, direction: "none" };
  }
  return {
    start: displayOffset(
      page.text,
      safeOffset(page.text, start - page.start, false),
    ),
    end: displayOffset(
      page.text,
      safeOffset(page.text, end - page.start, true),
    ),
    direction,
  };
}

export function replaceEditorPage(
  value: string,
  page: EditorPage,
  text: string,
) {
  return value.slice(0, page.start) + text + value.slice(page.end);
}
