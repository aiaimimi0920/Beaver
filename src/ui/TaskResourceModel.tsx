import { useEffect, useState, type ComponentProps } from "react";
import { ModelPreview } from "./ModelPreview";

export function mayPresentTaskResourceModel(
  visible: boolean,
  documentHidden: boolean,
  presented: boolean,
) {
  return visible && !documentHidden && !presented;
}

export function TaskResourceModel({
  visible,
  ...props
}: ComponentProps<typeof ModelPreview> & { visible: boolean }) {
  // The parent remounts this latch for each exact URI generation. Once
  // presented, keep the renderer mounted during transient hides to retain pose.
  const [presented, setPresented] = useState(false);
  useEffect(() => {
    if (!visible || presented) return;
    const present = () => {
      if (mayPresentTaskResourceModel(visible, document.hidden, presented))
        setPresented(true);
    };
    present();
    document.addEventListener("visibilitychange", present);
    return () => document.removeEventListener("visibilitychange", present);
  }, [visible, presented]);
  return presented ? <ModelPreview {...props} /> : null;
}
