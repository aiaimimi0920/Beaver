import { useState } from "react";
import { z } from "zod";
import { time, type ReleaseCheck } from "./types";

const required = z
  .string()
  .min(1)
  .refine((value) => value.trim() !== "");
const baseReceipt = z.object({
  releaseCheckId: required,
  snapshotId: required,
  scopeId: required,
  visualRequired: z.boolean(),
  scope: z.literal("export-snapshot"),
  checkedAt: z.iso.datetime({ offset: true }),
  runtimeVerified: z.literal(false),
});
const receiptSchema = z.discriminatedUnion("status", [
  baseReceipt.extend({ status: z.literal("verified"), path: required }),
  baseReceipt.extend({ status: z.literal("failed"), message: required }),
]);

function noRecords(raw: unknown) {
  return raw === undefined || (Array.isArray(raw) && raw.length === 0);
}

export function releaseExportRows(check: ReleaseCheck) {
  const raw = check.exports;
  if (noRecords(raw)) return { rows: [], skipped: 0 };
  if (!Array.isArray(raw)) return { rows: [], skipped: 1 };
  const rows = raw
    .flatMap((value, index) => {
      const parsed = receiptSchema.safeParse(value);
      if (!parsed.success) return [];
      const receipt = parsed.data;
      if (
        receipt.releaseCheckId !== check.id ||
        receipt.snapshotId !== check.snapshotId ||
        receipt.scopeId !== check.scopeId ||
        receipt.visualRequired !== check.visualRequired
      )
        return [];
      return [{ receipt, index, instant: Date.parse(receipt.checkedAt) }];
    })
    .sort((a, b) => b.instant - a.instant || b.index - a.index);
  return { rows, skipped: raw.length - rows.length };
}

export function ReleaseExportHistory({ check }: { check: ReleaseCheck }) {
  if (noRecords(check.exports)) return <p>尚无此候选的导出记录。</p>;
  return (
    <ExportHistoryDisclosure
      key={JSON.stringify([
        check.projectId,
        check.id,
        check.snapshotId,
        check.scopeId,
      ])}
      check={check}
    />
  );
}

function ExportHistoryDisclosure({ check }: { check: ReleaseCheck }) {
  const [open, setOpen] = useState(false);
  const history = open ? releaseExportRows(check) : null;
  return (
    <details
      onToggle={(event) => {
        if (event.target === event.currentTarget)
          setOpen(event.currentTarget.open);
      }}
    >
      <summary>导出历史</summary>
      {history && (
        <>
          <p>
            仅显示导出时已保存的回执。不会重新校验目录；不代表目录仍存在或游戏已试玩。
          </p>
          {history.skipped > 0 && (
            <p role="status">
              有 {history.skipped} 条回执与当前固定候选不符或不完整，未展示。
            </p>
          )}
          <ol className="validation-release-items">
            {history.rows.map(({ receipt, index }) => (
              <li key={index}>
                <p>
                  <strong
                    className={
                      receipt.status === "verified"
                        ? "validation-good"
                        : "validation-bad"
                    }
                  >
                    {receipt.status === "verified"
                      ? "导出时包完整性通过"
                      : "导出失败"}
                  </strong>
                  {" · "}
                  <time dateTime={receipt.checkedAt}>
                    {time(receipt.checkedAt)}
                  </time>
                </p>
                {receipt.status === "verified" ? (
                  <p>
                    输出目录：
                    <code
                      style={{
                        overflowWrap: "anywhere",
                        whiteSpace: "pre-wrap",
                      }}
                    >
                      {receipt.path}
                    </code>
                  </p>
                ) : (
                  <p style={{ overflowWrap: "anywhere" }}>{receipt.message}</p>
                )}
              </li>
            ))}
          </ol>
        </>
      )}
    </details>
  );
}
