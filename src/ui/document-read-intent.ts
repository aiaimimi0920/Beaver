export interface DocumentContents {
  path: string;
  text: string;
  revision: string | null;
}

export interface DocumentReadIntent {
  readonly path: string;
  readonly reload: boolean;
}

type DocumentReadState =
  | { status: "reading"; intent: DocumentReadIntent }
  | { status: "editedDuringReload" }
  | { status: "error"; message: string }
  | null;

export interface DocumentEditorState {
  selected: string;
  documents: Record<string, DocumentContents>;
  drafts: Record<string, string>;
  read: DocumentReadState;
}

export function selectCachedDocument(
  state: DocumentEditorState,
  path: string,
): DocumentEditorState {
  return state.selected === path
    ? state
    : { ...state, selected: path, read: null };
}

export function beginDocumentRead(
  state: DocumentEditorState,
  intent: DocumentReadIntent,
): DocumentEditorState {
  return {
    ...state,
    selected: intent.path,
    read: { status: "reading", intent },
  };
}

export function editSelectedDocument(
  state: DocumentEditorState,
  path: string,
  text: string,
): DocumentEditorState {
  const doc = state.documents[path];
  if (
    state.selected !== path ||
    !doc ||
    text === (state.drafts[path] ?? doc.text)
  )
    return state;
  return {
    ...state,
    drafts: { ...state.drafts, [path]: text },
    // Even editing back to the starting text doesn't re-authorize a previous
    // reload. Keep both the new draft and its original save revision.
    read:
      state.read?.status === "reading" && state.read.intent.reload
        ? { status: "editedDuringReload" }
        : state.read,
  };
}

export function finishDocumentRead(
  state: DocumentEditorState,
  intent: DocumentReadIntent,
  outcome: { document: DocumentContents } | { message: string },
): DocumentEditorState {
  if (
    state.selected !== intent.path ||
    state.read?.status !== "reading" ||
    state.read.intent !== intent
  )
    return state;
  const doc = "document" in outcome ? outcome.document : undefined;
  if (!doc || doc.path !== intent.path) {
    return {
      ...state,
      read: {
        status: "error",
        message:
          "message" in outcome ? outcome.message : "读回的资料路径不一致。",
      },
    };
  }
  const drafts = intent.reload ? { ...state.drafts } : state.drafts;
  if (intent.reload) delete drafts[intent.path];
  return {
    ...state,
    documents: { ...state.documents, [intent.path]: doc },
    drafts,
    read: null,
  };
}
