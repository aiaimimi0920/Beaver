import { useState, type ReactNode } from "react";

/** Disclose the controls on demand; active action sessions stay in the panel. */
export function ObjectTaskManagementDetails({
  children,
}: {
  children: ReactNode;
}) {
  const [expanded, setExpanded] = useState(false);
  return (
    <details
      onToggle={(event) => {
        if (event.target === event.currentTarget)
          setExpanded(event.currentTarget.open);
      }}
    >
      <summary>管理任务：派发、修订与取消</summary>
      {expanded && children}
    </details>
  );
}
