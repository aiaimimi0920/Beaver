import { useEffect, useState } from "react";
import { Dialog, Field } from "../components";
import { errorMessage } from "../notification-state";
import type { StreamBridge } from "./live-session";
import { validateTake } from "./take-import";

type Props = {
  session: StreamBridge;
  busy: boolean;
  current?: string;
  create: (text: string, type: "btake" | "bmus") => void;
};

export function TakeImport(props: Props) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button disabled={props.busy} onClick={() => setOpen(true)}>
        {props.current === undefined ? "导入演奏记录" : "提取乐谱"}
      </button>
      {open && <TakeDialog {...props} close={() => setOpen(false)} />}
    </>
  );
}

function TakeDialog({
  current,
  session,
  create,
  close,
}: Props & { close: () => void }) {
  const [file, setFile] = useState<File>();
  const input = current ?? file;
  const [result, setResult] = useState<{
    input: File | string;
    take?: Awaited<ReturnType<typeof validateTake>>;
    error?: string;
  }>();
  useEffect(() => {
    if (input === undefined) return;
    let active = true;
    void validateTake(input, session).then(
      (take) => {
        if (active) setResult({ input, take });
      },
      (err: unknown) => {
        if (active) setResult({ input, error: errorMessage(err) });
      },
    );
    return () => {
      active = false;
    };
  }, [input, session]);
  // Only an explicit confirmation for the current input can switch documents.
  const checked = result?.input === input ? result : undefined;
  const take = checked?.take;
  function confirm(type: "btake" | "bmus") {
    if (!take) return;
    close();
    create(type === "btake" ? take.text : take.score, type);
  }
  return (
    <Dialog
      title={current === undefined ? "导入演奏记录" : "提取演奏时的乐谱"}
      close={close}
    >
      {current === undefined && (
        <Field label="游戏保存的 .btake 文件（最多 256 KiB）">
          <input
            type="file"
            accept=".btake"
            onChange={(e) => setFile(e.target.files?.[0])}
          />
        </Field>
      )}
      {input !== undefined && !checked && <p role="status">正在核对演奏…</p>}
      {checked?.error && <p role="alert">{checked.error}</p>}
      {take && (
        <p role="status">
          已核对乐谱和操作：{take.seconds.toFixed(2)} 秒，{take.events} 个输入。
        </p>
      )}
      <p>
        记录可独立重放。提取乐谱只复制演奏时的原谱，不含操作。
        新草稿需另行保存，不覆盖原文件。切换资料会结束当前试听或实演。
      </p>
      <footer>
        <button onClick={close}>取消</button>
        <button disabled={!take} onClick={() => confirm("bmus")}>
          提取为乐谱草稿
        </button>
        {current === undefined && (
          <button disabled={!take} onClick={() => confirm("btake")}>
            打开记录草稿
          </button>
        )}
      </footer>
    </Dialog>
  );
}
