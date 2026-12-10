type ObjectChoice = { id: string; name: string };

export function draftObjectOptions(choices: readonly ObjectChoice[]) {
  return {
    ids: new Set(choices.map(({ id }) => id)),
    options: choices.map(({ id, name }) => (
      <option key={id} value={id}>
        {name || id}
      </option>
    )),
  };
}

export function ObjectTaskDraftObjectSelect({
  objectId,
  choices,
  change,
}: {
  objectId: string | null;
  choices: ReturnType<typeof draftObjectOptions>;
  change: (objectId: string | null) => void;
}) {
  return (
    <label>
      对象 ID
      <select
        value={objectId ?? ""}
        onChange={(event) => change(event.currentTarget.value || null)}
      >
        <option value="">未绑定对象</option>
        {choices.options}
        {objectId && !choices.ids.has(objectId) && (
          <option value={objectId} disabled>
            {objectId}（未列出，保留原绑定）
          </option>
        )}
      </select>
    </label>
  );
}
