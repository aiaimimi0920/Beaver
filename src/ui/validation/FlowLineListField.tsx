import { useLayoutEffect, useRef, useState, type ComponentProps } from "react";

type LineDraft = { text: string; items: string[] };

export function flowLineDraft(text: string): LineDraft {
  return { text, items: text.split("\n").filter(Boolean) };
}

function sameLines(left: readonly string[], right: readonly string[]) {
  return (
    left.length === right.length && left.every((line, i) => line === right[i])
  );
}

export function displayedFlowLineDraft(
  draft: LineDraft | null,
  items: readonly string[],
) {
  return draft && sameLines(draft.items, items) ? draft : null;
}

export function blankRequiredFlowLineDraft(
  required: boolean,
  text: string,
  items: readonly string[],
) {
  return required && text.length > 0 && items.length === 0;
}

type Props = Omit<
  ComponentProps<"textarea">,
  "value" | "defaultValue" | "onChange" | "ref"
> & {
  items: readonly string[];
  onItems: (items: string[]) => void;
};

const blankMessage = "请至少填写一项。";

export function FlowLineListField({
  items,
  onItems,
  required = false,
  ...props
}: Props) {
  const [draft, setDraft] = useState<LineDraft | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const matching = displayedFlowLineDraft(draft, items);
  if (draft && !matching) setDraft(null);
  const text = matching?.text ?? items.join("\n");
  const invalid = blankRequiredFlowLineDraft(required, text, items);
  useLayoutEffect(() => {
    input.current?.setCustomValidity(invalid ? blankMessage : "");
  }, [invalid]);
  return (
    <textarea
      {...props}
      ref={input}
      required={required}
      value={text}
      onChange={(event) => {
        const next = flowLineDraft(event.currentTarget.value);
        const blank = blankRequiredFlowLineDraft(
          required,
          next.text,
          next.items,
        );
        event.currentTarget.setCustomValidity(blank ? blankMessage : "");
        setDraft(next);
        if (!sameLines(next.items, items)) onItems(next.items);
      }}
    />
  );
}
