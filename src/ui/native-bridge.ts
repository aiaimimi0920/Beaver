import type { WindowState } from "../shared/window";
import type { NAccountStatus } from "./naccount-types";
import { createNativeChangeFeed } from "./native-change-feed";
import { nativeTitlebarCommand } from "./native-titlebar";

interface NativeApi {
  core: {
    invoke<T>(command: string, args?: Record<string, unknown>): Promise<T>;
  };
  event: {
    listen<T>(
      name: string,
      listener: (event: { payload: T }) => void,
    ): Promise<() => void>;
  };
}

const native = (window as Window & { __TAURI__?: NativeApi }).__TAURI__;
if (native && !window.beaver) {
  document.addEventListener("mousedown", (event) => {
    if (event.defaultPrevented || !(event.target instanceof Element)) return;
    const command = nativeTitlebarCommand(
      event.button,
      event.detail,
      Boolean(event.target.closest("[data-native-drag-region]")),
      Boolean(
        event.target.closest(
          "button, a, input, select, textarea, [role='button'], [contenteditable='true']",
        ),
      ),
    );
    if (!command) return;
    event.preventDefault();
    void native.core
      .invoke("beaver_window", { command })
      .catch((error) =>
        console.error("Native titlebar operation failed", error),
      );
  });
  const listen = <T>(event: string, listener: (value: T) => void) => {
    let disposed = false;
    let stop: (() => void) | undefined;
    void native.event
      .listen<T>(event, ({ payload }) => {
        if (!disposed) listener(payload);
      })
      .then((unlisten) => {
        if (disposed) unlisten();
        else stop = unlisten;
      })
      .catch((error) =>
        console.error("Native event subscription failed", error),
      );
    return () => {
      disposed = true;
      stop?.();
    };
  };
  window.beaver = {
    call: (method, input) =>
      native.core.invoke("beaver_call", { method, input: input ?? null }),
    account: (action) =>
      native.core.invoke<NAccountStatus>("beaver_account", { action }),
    music: {
      example: (example) =>
        native.core.invoke<string>("beaver_music_example", { example }),
      check: (source, replay = false) =>
        native.core.invoke("beaver_music_check", { source, replay }),
      edit: (source, edits) =>
        native.core.invoke("beaver_music_edit", { source, edits }),
      render: (source, bar, part) =>
        native.core.invoke("beaver_music_render", { source, bar, part }),
      event: (source, bar, offset, name) =>
        native.core.invoke("beaver_music_event", { source, bar, offset, name }),
      session: (request) =>
        native.core.invoke("beaver_music_session", { request }),
      afterRain: (request) =>
        native.core.invoke("beaver_after_rain", { request }),
      battle: (request) => native.core.invoke("beaver_battle", { request }),
      rescore: (take, source) =>
        native.core.invoke("beaver_music_rescore", { take, source }),
    },
    windowControl: (command) =>
      native.core.invoke<WindowState>("beaver_window", { command }),
    onWindowState: (listener) =>
      listen<WindowState>("beaver:window-state", listener),
    subscribe: createNativeChangeFeed((listener) =>
      listen("beaver:changed", listener),
    ),
    onPlanningChange: (projectId, listener) =>
      native.event.listen<{ projectId?: string } | null>(
        "beaver:planning-changed",
        ({ payload }) => {
          if (payload?.projectId === projectId) listener();
        },
      ),
  };
}
