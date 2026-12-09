import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  editorDisplayText,
  editorPageAt,
  editorPages,
  replaceEditorPage,
  selectionFocus,
  selectionFromDisplay,
  sourceTextAfterInput,
  selectionInPage,
  type EditorPage,
  type EditorSelection,
} from "./paged-editor-offsets";

interface Projection {
  value: string;
  page: EditorPage;
  columns: number;
}

interface Composition {
  source: Projection;
  columns?: number;
}

function readSelection(
  element: HTMLTextAreaElement,
  page: EditorPage,
): EditorSelection {
  return selectionFromDisplay(page, {
    start: element.selectionStart,
    end: element.selectionEnd,
    direction: element.selectionDirection || "none",
  });
}

function syncPage(
  element: HTMLTextAreaElement,
  page: EditorPage,
  selection?: EditorSelection,
) {
  const shown = editorDisplayText(page.text);
  if (element.value !== shown) element.value = shown;
  if (!selection || element !== element.ownerDocument.activeElement) return;
  const { start, end, direction } = selectionInPage(page, selection);
  if (
    element.selectionStart !== start ||
    element.selectionEnd !== end ||
    element.selectionDirection !== direction
  ) {
    element.setSelectionRange(start, end, direction);
  }
}

export function PagedEditor({
  value,
  change,
  label,
  disabled = false,
}: {
  value: string;
  change: (text: string) => void;
  label: string;
  disabled?: boolean;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const [columns, setColumns] = useState(30);
  const [anchor, setAnchor] = useState(0);
  const pages = useMemo(() => editorPages(value, columns), [value, columns]);
  const current = editorPageAt(pages, anchor);
  const page = pages[current]!;
  const initial = useRef(editorDisplayText(page.text));
  const latest = useRef<Projection>({ value, page, columns });
  const composition = useRef<Composition | null>(null);
  const restore = useRef<{ value: string; selection: EditorSelection } | null>(
    null,
  );

  useLayoutEffect(() => {
    latest.current = { value, page, columns };
    if (!ref.current || composition.current) return;
    const pending = restore.current;
    restore.current = null;
    syncPage(
      ref.current,
      page,
      pending?.value === value ? pending.selection : undefined,
    );
  });

  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(() => {
      const width = element.clientWidth;
      // Preserve the real viewport and caret projection while the tab is hidden.
      if (!width) return;
      const measured = Math.max(1, Math.floor((width - 24) / 16));
      const source = latest.current;
      if (composition.current) {
        composition.current.columns = measured;
        return;
      }
      if (measured === source.columns) return;
      if (element === element.ownerDocument.activeElement) {
        const selection = readSelection(element, source.page);
        restore.current = { value: source.value, selection };
        setAnchor(selectionFocus(selection));
      }
      setColumns(measured);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  function writePage(element: HTMLTextAreaElement, source: Projection) {
    const text = sourceTextAfterInput(source.page, element.value);
    const next = replaceEditorPage(source.value, source.page, text);
    const selection = readSelection(element, {
      start: source.page.start,
      end: source.page.start + text.length,
      text,
    });
    restore.current = { value: next, selection };
    setAnchor(selectionFocus(selection));
    if (next !== source.value) change(next);
  }

  function finishComposition() {
    const active = composition.current;
    if (!active) return;
    // Read after the browser has updated the final native textarea content.
    queueMicrotask(() => {
      if (composition.current !== active) return;
      composition.current = null;
      const element = ref.current;
      if (!element) return;
      if (latest.current.value === active.source.value && !element.disabled) {
        writePage(element, active.source);
      } else {
        // A replacement draft or disabled editor is authoritative, not the
        // provisional text from an earlier edit.
        restore.current = null;
        syncPage(element, latest.current.page);
      }
      if (active.columns !== undefined) setColumns(active.columns);
    });
  }

  function navigate(index: number) {
    if (composition.current || !pages[index]) return;
    restore.current = null;
    setAnchor(pages[index].start);
  }

  return (
    <div className="paged-editor">
      <textarea
        ref={ref}
        aria-label={label}
        disabled={disabled}
        defaultValue={initial.current}
        onCompositionStart={() => {
          composition.current = { source: latest.current };
        }}
        onCompositionEnd={finishComposition}
        onChange={(event) => {
          // Keep the browser's real IME transaction intact. Synchronizing
          // value here would truncate interim text and restart composition.
          if (
            composition.current ||
            (event.nativeEvent as InputEvent).isComposing
          )
            return;
          writePage(event.currentTarget, latest.current);
        }}
      />
      <div className="page-controls">
        <button
          disabled={!current}
          onClick={() => navigate(current - 1)}
          aria-label={`${label}上一页`}
        >
          ‹
        </button>
        <span>
          {current + 1} / {pages.length}
        </span>
        <button
          disabled={current + 1 >= pages.length}
          onClick={() => navigate(current + 1)}
          aria-label={`${label}下一页`}
        >
          ›
        </button>
      </div>
    </div>
  );
}
