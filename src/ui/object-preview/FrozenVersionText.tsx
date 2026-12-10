import { useId, useLayoutEffect, useRef, useState } from "react";

export const SMALL_TEXT_LIMIT = 64 * 1024;
const CHUNK_UNITS = 8 * 1024;
const LINE_WINDOW = 128;
const QUERY_LIMIT = 256;

function pageStart(text: string, offset: number) {
  if (offset <= 0) return 0;
  if (offset >= text.length) return text.length;
  const windowStart = offset - LINE_WINDOW;
  const line = text.slice(windowStart, offset).lastIndexOf("\n");
  if (line >= 0) return windowStart + line + 1;
  const left = text.charCodeAt(offset - 1);
  const right = text.charCodeAt(offset);
  if (
    (left === 13 && right === 10) ||
    (left >= 0xd800 && left <= 0xdbff && right >= 0xdc00 && right <= 0xdfff)
  )
    return offset - 1;
  return offset;
}

function pageBounds(text: string, page: number) {
  return [
    pageStart(text, page * CHUNK_UNITS),
    pageStart(text, (page + 1) * CHUNK_UNITS),
  ] as const;
}

export function frozenTextPage(text: string, page: number) {
  const [start, end] = pageBounds(text, page);
  return text.slice(start, end);
}

export function findFrozenText(
  text: string,
  query: string,
  previous: number,
  direction: "next" | "previous",
) {
  if (!query || query.length > QUERY_LIMIT) return -1;
  if (direction === "previous") {
    const match = previous > 0 ? text.lastIndexOf(query, previous - 1) : -1;
    return match < 0 ? text.lastIndexOf(query) : match;
  }
  const match = text.indexOf(query, previous + 1);
  return match < 0 ? text.indexOf(query) : match;
}

function containingPage(text: string, offset: number) {
  const nominal = Math.floor(offset / CHUNK_UNITS);
  return offset >= pageStart(text, (nominal + 1) * CHUNK_UNITS)
    ? nominal + 1
    : nominal;
}

const textStyle = {
  whiteSpace: "pre-wrap",
  overflowWrap: "anywhere",
  maxHeight: "32rem",
  overflow: "auto",
} as const;

const controls = {
  display: "flex",
  flexWrap: "wrap",
  gap: 6,
  alignItems: "center",
} as const;

export function FrozenVersionText({ text }: { text: string }) {
  if (text.length <= SMALL_TEXT_LIMIT)
    return <pre style={textStyle}>{text}</pre>;
  return <LongFrozenVersionText text={text} />;
}

function LongFrozenVersionText({ text }: { text: string }) {
  const [page, setPage] = useState(0);
  const [typed, setTyped] = useState("1");
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState<{ query: string; offset: number }>();
  const point = useRef<HTMLPreElement>(null);
  const mark = useRef<HTMLElement>(null);
  const jumpInput = useId();
  const searchInput = useId();
  const visibility = useId();
  const pages = Math.ceil(text.length / CHUNK_UNITS);
  const current = Math.min(page, pages - 1);
  const [start, end] = pageBounds(text, current);
  const piece = text.slice(start, end);
  const result = search?.query === query ? search : undefined;
  const match = result?.offset ?? -1;
  const markStart = Math.max(0, match - start);
  const markEnd =
    match >= 0 ? Math.min(piece.length, match + query.length - start) : -1;
  const show = (next: number) => {
    setPage(next);
    setTyped(String(next + 1));
    if (point.current) point.current.scrollTop = 0;
  };
  const find = (direction: "next" | "previous") => {
    const offset = findFrozenText(text, query, match, direction);
    setSearch({ query, offset });
    if (offset >= 0) show(containingPage(text, offset));
  };
  useLayoutEffect(() => {
    if (!point.current || !mark.current) return;
    const view = point.current.getBoundingClientRect();
    const found = mark.current.getBoundingClientRect();
    if (found.top < view.top || found.bottom > view.bottom)
      point.current.scrollTop += found.top - view.top;
  }, [result, current]);

  return (
    <div>
      <p id={visibility}>
        大文本分段显示，原文未截断。可以直接跳页或搜索全文。
      </p>
      <div aria-label="冻结正文翻页" role="group" style={controls}>
        <button type="button" disabled={!current} onClick={() => show(0)}>
          首页
        </button>
        <button
          type="button"
          disabled={!current}
          onClick={() => show(current - 1)}
        >
          上一页
        </button>
        <span aria-live="polite" aria-atomic="true">
          第 {current + 1} / {pages} 页
        </span>
        <button
          type="button"
          disabled={current >= pages - 1}
          onClick={() => show(current + 1)}
        >
          下一页
        </button>
        <button
          type="button"
          disabled={current >= pages - 1}
          onClick={() => show(pages - 1)}
        >
          末页
        </button>
      </div>
      <form
        style={controls}
        onSubmit={(event) => {
          event.preventDefault();
          const next = Number(typed);
          if (Number.isSafeInteger(next) && next >= 1 && next <= pages)
            show(next - 1);
        }}
      >
        <label htmlFor={jumpInput}>跳到页码</label>
        <input
          id={jumpInput}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          type="number"
          min={1}
          max={pages}
          step={1}
          required
          style={{ width: "7ch" }}
        />
        <button type="submit">跳页</button>
      </form>
      <form
        style={controls}
        onSubmit={(event) => {
          event.preventDefault();
          if (query) find("next");
        }}
      >
        <label htmlFor={searchInput}>搜索全文（区分大小写）</label>
        <input
          id={searchInput}
          type="search"
          value={query}
          maxLength={QUERY_LIMIT}
          style={{ minWidth: 0, maxWidth: "100%" }}
          onChange={(event) => {
            setQuery(event.target.value);
            setSearch(undefined);
          }}
        />
        <button
          type="button"
          disabled={!query}
          onClick={() => find("previous")}
        >
          上一个匹配
        </button>
        <button type="submit" disabled={!query}>
          下一个匹配
        </button>
        <span role="status">
          {result &&
            (match >= 0
              ? `匹配在第 ${containingPage(text, match) + 1} 页`
              : "未找到匹配")}
        </span>
      </form>
      <pre
        ref={point}
        style={textStyle}
        tabIndex={0}
        aria-label="冻结文本当前页"
        aria-describedby={visibility}
      >
        {markStart < markEnd ? (
          <>
            {piece.slice(0, markStart)}
            <mark ref={mark}>{piece.slice(markStart, markEnd)}</mark>
            {piece.slice(markEnd)}
          </>
        ) : (
          piece
        )}
      </pre>
    </div>
  );
}
