import { useEffect, useState } from "react";
import type { Asset, Reference } from "../shared/types";
import { call, type Run } from "./api";
import { Dialog, Field } from "./components";
import {
  beginDocumentRead,
  editSelectedDocument,
  finishDocumentRead,
  selectCachedDocument,
  type DocumentContents,
  type DocumentEditorState,
  type DocumentReadIntent,
} from "./document-read-intent";
import { saveExactDocument } from "./document-save-receipt";
import { errorMessage } from "./notification-state";
import { z } from "zod";

const savedDrafts = z.record(
  z.string(),
  z.object({
    base: z.object({
      path: z.string(),
      text: z.string().max(512000),
      revision: z.string().nullable(),
    }),
    text: z.string().max(512000),
  }),
);
function loadDrafts(key: string) {
  try {
    return savedDrafts.parse(JSON.parse(localStorage.getItem(key) ?? "{}"));
  } catch {
    return {};
  }
}

export function DocumentsView({
  projectId,
  run,
  addReference,
}: {
  projectId: string;
  run: Run;
  addReference: (ref: Reference) => void;
}) {
  const [files, setFiles] = useState<string[]>([]);
  const storageKey = `beaver.document-drafts.v1.${projectId}`;
  const [editor, setEditor] = useState<DocumentEditorState>(() => {
    const entries = Object.entries(loadDrafts(storageKey));
    return {
      selected: "",
      documents: Object.fromEntries(
        entries.map(([key, value]) => [key, value.base]),
      ),
      drafts: Object.fromEntries(
        entries.map(([key, value]) => [key, value.text]),
      ),
      read: null,
    };
  });
  const { selected, documents, drafts, read } = editor;
  const [storageError, setStorageError] = useState(false);
  useEffect(() => {
    try {
      localStorage.setItem(
        storageKey,
        JSON.stringify(
          Object.fromEntries(
            Object.entries(documents)
              .filter(
                ([key, value]) =>
                  value.revision === null ||
                  (drafts[key] !== undefined && drafts[key] !== value.text),
              )
              .map(([key, base]) => [
                key,
                { base, text: drafts[key] ?? base.text },
              ]),
          ),
        ),
      );
      setStorageError(false);
    } catch {
      setStorageError(true);
    }
  }, [documents, drafts, storageKey]);
  const [query, setQuery] = useState("");
  const [newPath, setNewPath] = useState("docs/world/世界观.md");
  const [creating, setCreating] = useState(false);
  const [reload, setReload] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const doc = documents[selected];
  const text = drafts[selected] ?? doc?.text ?? "";
  const dirty = !!doc && text !== doc.text;
  async function refresh() {
    const assets = await call<Asset[]>("assets", { id: projectId });
    setFiles(assets.filter((a) => a.path.endsWith(".md")).map((a) => a.path));
  }
  useEffect(() => {
    void run(refresh);
  }, [projectId]);
  function open(file: string, force = false) {
    setReload(null);
    if (!force && Object.hasOwn(documents, file)) {
      setEditor((state) => selectCachedDocument(state, file));
      return;
    }
    if (read?.status === "reading" && selected === file) return;
    const intent: DocumentReadIntent = { path: file, reload: force };
    setEditor((state) => beginDocumentRead(state, intent));
    // This read owns only its exact editor intent. Its completion never
    // changes the selection or reloads the surrounding project.
    void (async () => {
      try {
        const document = await call<DocumentContents>("document.read", {
          id: projectId,
          path: file,
        });
        setEditor((state) => finishDocumentRead(state, intent, { document }));
      } catch (error) {
        const message = errorMessage(error);
        setEditor((state) => finishDocumentRead(state, intent, { message }));
      }
    })();
  }
  function save() {
    if (
      !doc ||
      busy ||
      read?.status === "reading" ||
      (!dirty && doc.revision !== null)
    )
      return;
    const submitted = text;
    const file = selected;
    setBusy(true);
    void run(async () => {
      const value = await saveExactDocument(
        { id: projectId, path: file, text: submitted, revision: doc.revision },
        (input) => call("document.save", input),
        "__TAURI__" in window,
      );
      setEditor((state) => {
        const nextDrafts = { ...state.drafts };
        if (nextDrafts[file] === submitted) delete nextDrafts[file];
        return {
          ...state,
          documents: { ...state.documents, [file]: value },
          drafts: nextDrafts,
          read:
            state.selected === file &&
            state.read?.status === "editedDuringReload"
              ? null
              : state.read,
        };
      });
      await refresh();
    }).finally(() => setBusy(false));
  }
  return (
    <div className="real-documents">
      {storageError && (
        <div role="alert">草稿缓存失败，请保存资料后再离开。</div>
      )}
      <aside>
        <header>
          <input
            aria-label="查找资料"
            placeholder="查找资料"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button onClick={() => setCreating(true)}>＋</button>
          <button aria-label="刷新资料" onClick={() => void run(refresh)}>
            ↻
          </button>
        </header>
        {[...new Set([...files, ...Object.keys(documents)])]
          .filter((file) => file.toLowerCase().includes(query.toLowerCase()))
          .sort()
          .map((file) => (
            <button
              className={selected === file ? "selected" : ""}
              key={file}
              aria-current={selected === file ? "true" : undefined}
              onClick={() => open(file)}
            >
              {file}
              {drafts[file] !== undefined &&
              drafts[file] !== documents[file]?.text
                ? " *"
                : ""}
            </button>
          ))}
      </aside>
      <section>
        {read?.status === "reading" && (
          <p role="status">正在读取资料：{selected}</p>
        )}
        {read?.status === "editedDuringReload" && (
          <p role="status">重新读取期间有新编辑，已保留草稿与原版本。</p>
        )}
        {read?.status === "error" && (
          <p role="alert">
            无法读取 {selected}：{read.message}
          </p>
        )}
        {doc ? (
          <>
            <header>
              <strong>
                {selected}
                {dirty ? " *" : ""}
              </strong>
              <button
                disabled={busy || read?.status === "reading"}
                onClick={() =>
                  dirty ? setReload(selected) : open(selected, true)
                }
              >
                重新读取
              </button>
              <button
                disabled={
                  busy ||
                  read?.status === "reading" ||
                  (!dirty && doc.revision !== null)
                }
                onClick={save}
              >
                保存
              </button>
              <button
                onClick={() =>
                  addReference({
                    path: selected,
                    note: "请先读取这份资料，依据我的目标修改或补充。",
                  })
                }
                disabled={
                  doc.revision === null || dirty || read?.status === "reading"
                }
              >
                交给 AI
              </button>
            </header>
            <textarea
              key={selected}
              className="document-source"
              aria-label="资料正文"
              spellCheck={false}
              value={text}
              onChange={(e) => {
                const next = e.target.value;
                setEditor((state) =>
                  editSelectedDocument(state, selected, next),
                );
              }}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === "s") {
                  e.preventDefault();
                  save();
                }
              }}
            />
          </>
        ) : !selected ? (
          <div className="muted">选择资料</div>
        ) : null}
      </section>
      <aside className="document-outline">
        {text
          .split("\n")
          .filter((line) => /^#{1,6} /.test(line))
          .map((line, i) => (
            <div key={i}>{line.replace(/^#+ /, "")}</div>
          ))}
      </aside>
      {creating && (
        <Dialog title="新建资料" close={() => setCreating(false)}>
          <Field label="文件路径">
            <input
              value={newPath}
              onChange={(e) => setNewPath(e.target.value)}
            />
          </Field>
          <footer>
            <button
              disabled={!newPath.endsWith(".md")}
              onClick={() => {
                if (files.includes(newPath) || documents[newPath]) {
                  open(newPath);
                } else {
                  setReload(null);
                  setEditor((state) => ({
                    ...state,
                    selected: newPath,
                    read: null,
                    documents: {
                      ...state.documents,
                      [newPath]: { path: newPath, text: "", revision: null },
                    },
                  }));
                }
                setCreating(false);
              }}
            >
              创建
            </button>
          </footer>
        </Dialog>
      )}
      {reload && (
        <Dialog title="放弃当前草稿？" close={() => setReload(null)}>
          <p>{reload}</p>
          <footer>
            <button onClick={() => setReload(null)}>保留草稿</button>
            <button
              className="danger"
              disabled={busy || reload !== selected}
              onClick={() => open(reload, true)}
            >
              重新读取
            </button>
          </footer>
        </Dialog>
      )}
    </div>
  );
}
