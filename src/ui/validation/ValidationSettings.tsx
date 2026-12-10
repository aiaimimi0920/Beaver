import { useEffect, useState } from "react";
import { Field } from "../components";
import type { Mutate, ValidationSettings as Settings } from "./types";
import { perform } from "./useValidation";

export interface EncoderDraft {
  value: string;
  basedOn: string;
}

export function validationEncoderDraft(
  draft: EncoderDraft | undefined,
  saved: string,
) {
  const active = draft?.value === saved ? undefined : draft;
  return {
    value: active?.value ?? saved,
    dirty: Boolean(active),
    conflict: Boolean(active && active.basedOn !== saved),
  };
}

export function ValidationSettings({
  settings,
  mutate,
  busy,
}: {
  settings: Settings;
  mutate: Mutate;
  busy: boolean;
}) {
  const [draft, setDraft] = useState<EncoderDraft>();
  const {
    value: ffmpeg,
    dirty,
    conflict,
  } = validationEncoderDraft(draft, settings.ffmpeg);
  useEffect(() => {
    setDraft((current) =>
      current?.value === settings.ffmpeg ? undefined : current,
    );
  }, [settings.ffmpeg]);
  const editEncoder = (value: string) =>
    setDraft((current) =>
      value === settings.ffmpeg
        ? undefined
        : { value, basedOn: current?.basedOn ?? settings.ffmpeg },
    );
  function save(visualRequired: boolean, encoder = settings.ffmpeg) {
    perform(
      mutate("validation.settings.save", {
        expectedRevision: settings.revision,
        settings: { ...settings, visualRequired, ffmpeg: encoder },
      }),
    );
  }
  return (
    <section className="validation-settings">
      <label className="check">
        <input
          type="checkbox"
          checked={settings.visualRequired}
          disabled={busy}
          onChange={(e) => save(e.target.checked)}
        />
        正式发布前强制运行一次画面诊断
      </label>
      <small>
        普通任务由代码验收和安全合入决定完成；画面可以稍后查看。内部验证导出不受正式发布绿灯限制。
      </small>
      <details>
        <summary>录像设置</summary>
        <Field label="FFmpeg 可执行文件（留空使用 PATH）">
          <input
            value={ffmpeg}
            onChange={(e) => editEncoder(e.target.value)}
            placeholder="ffmpeg"
          />
        </Field>
        {conflict && (
          <div role="alert">
            <p>已保存的 FFmpeg 路径已变化。你的输入仍保留，请核对后再保存。</p>
            <p>
              最新路径：
              <code>{settings.ffmpeg || "留空（使用 PATH）"}</code>
            </p>
            <button disabled={busy} onClick={() => setDraft(undefined)}>
              采用已保存路径
            </button>
            <button
              disabled={busy}
              onClick={() =>
                setDraft({ value: ffmpeg, basedOn: settings.ffmpeg })
              }
            >
              保留我的输入并复核
            </button>
          </div>
        )}
        <button
          disabled={busy || conflict || !dirty}
          onClick={() => {
            if (!busy && !conflict && dirty)
              save(settings.visualRequired, ffmpeg);
          }}
        >
          保存录像设置
        </button>
      </details>
    </section>
  );
}
