import { Fragment, useEffect, useState } from "react";
import type { Asset, Reference } from "../shared/types";
import { call, type Run } from "./api";
import { Dialog, Field } from "./components";
import { MusicWorkbench } from "./music/MusicWorkbench";
import { MusicAttach } from "./music/MusicAttach";
import { TakeImport } from "./music/TakeImport";
import { addMusicDraft, type DraftKind } from "./music/take-import";
import { openedTakes } from "./music/take-comparison";
import {
  beginDocumentRead,
  editSelectedDocument,
  finishDocumentRead,
  selectCachedDocument,
  type DocumentContents,
  type DocumentReadIntent,
} from "./document-read-intent";
import { saveExactDocument } from "./document-save-receipt";
import { errorMessage } from "./notification-state";
import { draftKey, restoreEditor } from "./document-drafts";

export function DocumentsView({
  projectId,
  initialDraft,
  run,
  addReference,
}: {
  projectId: string;
  initialDraft?: string;
  run: Run;
  addReference: (ref: Reference) => void;
}) {
  const [files, setFiles] = useState<string[]>([]);
  const storageKey = draftKey(projectId);
  const [restored] = useState(() => restoreEditor(storageKey, initialDraft));
  const [editor, setEditor] = useState(restored.editor);
  const { selected, documents, drafts, read } = editor;
  const [storageError, setStorageError] = useState(false);
  useEffect(() => {
    if (restored.unreadable) return;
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
  }, [documents, drafts, storageKey, restored.unreadable]);
  const [query, setQuery] = useState("");
  const [newPath, setNewPath] = useState("docs/world/世界观.md");
  const [creating, setCreating] = useState<"score" | "document">();
  const [example, setExample] = useState<string>();
  const [template, setTemplate] = useState<"harbor" | "rain">("rain");
  const [exampleError, setExampleError] = useState("");
  const music = window.beaver.music;
  const score = music && selected.endsWith(".bmus");
  const replay = !!music && selected.endsWith(".btake");
  const newScore = creating === "score";
  const existing = files.includes(newPath) || Object.hasOwn(documents, newPath);
  useEffect(() => {
    if (!newScore || !music) return;
    let active = true;
    void music
      .example(template)
      .then((sample) => {
        if (typeof sample !== "string" || !sample)
          throw new Error("内置乐谱读取失败");
        if (active) setExample(sample);
      })
      .catch((error: unknown) => {
        if (active) setExampleError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [newScore, music, template]);
  const [reload, setReload] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const doc = documents[selected];
  const text = drafts[selected] ?? doc?.text ?? "";
  const dirty = !!doc && text !== doc.text;
  async function refresh() {
    const assets = await call<Asset[]>("assets", { id: projectId });
    setFiles(
      assets
        .filter(
          (a) =>
            a.path.endsWith(".md") || (music && /\.(bmus|btake)$/.test(a.path)),
        )
        .map((a) => a.path),
    );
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
  function createMusicDraft(record: string, type: DraftKind = "btake") {
    const id = crypto.randomUUID();
    setQuery("");
    setReload(null);
    setEditor((state) => addMusicDraft(state, record, type, id));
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
      {restored.unreadable && (
        <div role="alert">
          无法读取旧草稿，已暂停草稿缓存。请保存资料后再离开。
        </div>
      )}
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
          <button
            aria-label="新建资料"
            onClick={() => {
              setNewPath("docs/world/世界观.md");
              setCreating("document");
            }}
          >
            ＋
          </button>
          <button aria-label="刷新资料" onClick={() => void run(refresh)}>
            ↻
          </button>
        </header>
        {music && (
          <button
            onClick={() => {
              setExample(undefined);
              setExampleError("");
              setNewPath("music/" + template + ".bmus");
              setCreating("score");
            }}
          >
            ＋ 新建乐谱
          </button>
        )}
        {music?.session && (
          <TakeImport
            session={music.session}
            busy={busy || read?.status === "reading"}
            create={createMusicDraft}
          />
        )}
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
          <Fragment key={selected}>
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
                    note: score
                      ? "读取这份 .bmus 乐谱，只修改指定部分，使用 beaver_music_score 校验。"
                      : "请先读取这份资料，依据我的目标修改或补充。",
                  })
                }
                disabled={
                  doc.revision === null || dirty || read?.status === "reading"
                }
              >
                交给 AI
              </button>
              {replay && music?.session && (
                <TakeImport
                  session={music.session}
                  busy={busy || read?.status === "reading"}
                  current={text}
                  create={createMusicDraft}
                />
              )}
              {(score || replay) && (
                <MusicAttach
                  key={JSON.stringify([
                    projectId,
                    selected,
                    doc.revision,
                    dirty,
                  ])}
                  id={projectId}
                  path={selected}
                  revision={dirty ? null : doc.revision}
                  busy={busy || read?.status === "reading"}
                  setBusy={setBusy}
                  run={run}
                />
              )}
            </header>
            {(score || replay) && (
              <MusicWorkbench
                text={text}
                takes={openedTakes(editor)}
                replay={replay}
                capture={createMusicDraft}
                captureVariant={(take) => createMusicDraft(take, "rescore")}
                captureReview={(take) => createMusicDraft(take, "review")}
                baseline={doc.revision === null ? undefined : doc.text}
                change={(next) =>
                  setEditor((state) =>
                    editSelectedDocument(state, selected, next),
                  )
                }
              />
            )}
            <textarea
              className="document-source"
              aria-label={score ? "乐谱源码" : replay ? "演奏记录" : "资料正文"}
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
          </Fragment>
        ) : !selected ? (
          <div className="muted">选择资料</div>
        ) : null}
      </section>
      <aside className="document-outline">
        {score ? (
          <div>
            4/4 拍 · 每小节 16 格<br />
            旋律：[起始格，音级，格数]
            <br />
            源码从第 0 格起算，界面从第 1 格起算
            <br />
            展开「旋律与和弦」改音符，勾选「循环本小节」反复试听。
            <br />
            紧张鼓组：
            <br />k 底鼓 · s 军鼓
            <br />h 镲 · . 休止
            <br />
            点鼓格循环切换
          </div>
        ) : (
          text
            .split("\n")
            .filter((line) => /^#{1,6} /.test(line))
            .map((line, i) => <div key={i}>{line.replace(/^#+ /, "")}</div>)
        )}
      </aside>
      {creating && (
        <Dialog
          title={newScore ? "新建乐谱" : "新建资料"}
          close={() => setCreating(undefined)}
        >
          {newScore && (
            <Field label="创作起点">
              <select
                value={template}
                onChange={(e) => {
                  const next = e.target.value === "rain" ? "rain" : "harbor";
                  if (newPath === "music/" + template + ".bmus")
                    setNewPath("music/" + next + ".bmus");
                  setExample(undefined);
                  setExampleError("");
                  setTemplate(next);
                }}
              >
                <option value="rain">雨亭 · 拨弦、钟鸣与风雨（v2）</option>
                <option value="harbor">星港 · 经典双编曲（v1）</option>
              </select>
            </Field>
          )}
          <Field label="文件路径">
            <input
              value={newPath}
              onChange={(e) => setNewPath(e.target.value)}
            />
          </Field>
          {existing ? (
            <p role="status">
              路径已存在，打开不会覆盖原稿。新建请换个文件名。
            </p>
          ) : (
            newScore &&
            (exampleError ? (
              <p role="alert">{exampleError}</p>
            ) : (
              <p role="status">
                {example
                  ? "以八小节原创乐谱为起点，保存后写入项目。"
                  : "正在读取内置乐谱…"}
              </p>
            ))
          )}
          <footer>
            <button
              disabled={
                !newPath.endsWith(newScore ? ".bmus" : ".md") ||
                (newScore && !existing && !example)
              }
              onClick={() => {
                if (existing) {
                  open(newPath);
                } else {
                  setReload(null);
                  setEditor((state) => ({
                    ...state,
                    selected: newPath,
                    read: null,
                    documents: {
                      ...state.documents,
                      [newPath]: {
                        path: newPath,
                        text: newScore ? example! : "",
                        revision: null,
                      },
                    },
                  }));
                }
                setCreating(undefined);
              }}
            >
              {existing ? "打开已有文件" : "创建"}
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
