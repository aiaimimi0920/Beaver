import { useId } from "react";
import {
  publicationNoteByteLimit,
  type publicationNoteBudget,
} from "../../shared/object-publication";

export function PublicationNoteField({
  label,
  value,
  budget,
  change,
}: {
  label: string;
  value: string;
  budget: ReturnType<typeof publicationNoteBudget>;
  change: (value: string) => void;
}) {
  const id = useId();
  const labelId = id + "-label";
  const descriptionId = id + "-budget";
  const error = budget.over
    ? "超出上限，请缩短此处说明。"
    : value && !budget.valid
      ? "请填写实际说明，不能只有空白。"
      : "";
  return (
    <label>
      <span id={labelId}>{label}</span>
      <textarea
        value={value}
        required
        aria-labelledby={labelId}
        aria-describedby={descriptionId}
        aria-invalid={error ? true : undefined}
        onChange={(event) => change(event.currentTarget.value)}
      />
      <small id={descriptionId}>
        {budget.bytes} / {publicationNoteByteLimit} UTF-8 字节
        <span aria-live="polite">{error ? " · " + error : ""}</span>
      </small>
    </label>
  );
}
