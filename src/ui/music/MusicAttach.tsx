import { useState } from "react";
import { call, type Run } from "../api";
import { Dialog } from "../components";
import { verifyAttach } from "./attach-receipt";

type Props = {
  id: string;
  path: string;
  revision: string | null;
  busy: boolean;
  setBusy: (busy: boolean) => void;
  run: Run;
};

export function MusicAttach({ id, path, revision, busy, setBusy, run }: Props) {
  const [dialog, setDialog] = useState(false);
  const [upgrade, setUpgrade] = useState(false);
  const disabled = !revision || busy;
  const replay = path.endsWith(".btake");
  function install() {
    if (!revision || busy) return;
    const input = {
      id,
      path,
      revision,
      upgrade,
      mode: replay ? ("take" as const) : ("score" as const),
    };
    setBusy(true);
    setDialog(false);
    void run(
      async () => {
        verifyAttach(input, await call("music.attach", input));
      },
      replay
        ? "已设为开场演奏。重新运行游戏将重放一次，可在任务记录中回退。"
        : "已设为启动配乐。请重新运行游戏；可在任务记录中回退。",
    ).finally(() => setBusy(false));
  }
  return (
    <>
      <button
        disabled={disabled}
        title={
          !revision
            ? replay
              ? "请先保存演奏记录"
              : "请先保存当前乐谱"
            : undefined
        }
        onClick={() => {
          setUpgrade(false);
          setDialog(true);
        }}
      >
        {replay ? "设为开场演奏" : "接入游戏"}
      </button>
      {dialog && (
        <Dialog
          title={replay ? "将这份记录设为开场演奏？" : "设为游戏启动配乐？"}
          close={() => setDialog(false)}
        >
          {replay ? (
            <>
              <p>
                启动时只重放一次 {path}
                ，替换原来的启动配乐。重放期间不响应实时音乐控制，结束后不自动切回。
              </p>
              <p>
                接入不会上传或发布游戏。通过 Beaver 导出 Windows
                游戏时，将包含这份记录的完整乐谱和操作时间线。请确认有权公开。修改记录后需重新接入。
              </p>
              <p>
                Beaver
                只为本次选中的记录添加导出路径。已有预设仍可能包含其他文件，请核对导出清单。
              </p>
            </>
          ) : (
            <>
              <p>
                启动游戏后自动演奏 {path}
                。再次保存这份乐谱后，重新运行游戏即可听到修改。将更新已有的
                Windows 导出预设。
              </p>
              <p>
                接入不会改写玩法。新版「夜航调饮室」已为 music/nightbar.bmus
                连接加料、配错和满意等事件。其他项目可用「交给 AI」把玩法连接到
                BeaverMusic.dispatch 和 beat 信号。
              </p>
            </>
          )}
          <p>
            适用于 Windows x64、Godot 4.4 及以上。将安装本地原生插件到
            addons/beaver_music，修改 project.godot。可在任务记录中回退。
          </p>
          <label>
            <input
              type="checkbox"
              checked={upgrade}
              onChange={(e) => setUpgrade(e.target.checked)}
            />
            升级已核验的旧版插件。仅在已有旧版时勾选，升级后请重新试听并验证玩法。
          </label>
          <footer>
            <button onClick={() => setDialog(false)}>取消</button>
            <button disabled={disabled} onClick={install}>
              {replay
                ? upgrade
                  ? "升级并设为开场演奏"
                  : "确认设为开场演奏"
                : upgrade
                  ? "升级并接入"
                  : "安装并接入"}
            </button>
          </footer>
        </Dialog>
      )}
    </>
  );
}
