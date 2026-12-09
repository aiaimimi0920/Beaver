type DialogKey = Pick<
  KeyboardEvent,
  "key" | "defaultPrevented" | "isComposing" | "keyCode"
>;

export function shouldDismissDialog(event: DialogKey): boolean {
  // Some input methods still signal that they own the key with VK_PROCESSKEY
  // (229), even if the composing flag is absent from that event.
  return (
    event.key === "Escape" &&
    !event.defaultPrevented &&
    !event.isComposing &&
    event.keyCode !== 229
  );
}
