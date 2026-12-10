import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";
import {
  accountAction,
  type NAccountAction,
  type NAccountStatus,
} from "./naccount-types";

export function NAccountRail() {
  const request = window.beaver?.account;
  const [view, setView] = useState<NAccountStatus>({ status: "unconfigured" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const serial = useRef(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!request) return;
    let active = true;
    const fetchStatus = async () => {
      if (inFlight.current) return;
      const ticket = ++serial.current;
      try {
        const status = await request("status");
        if (active && ticket === serial.current) {
          setError("");
          setView(status);
        }
      } catch {
        if (active && ticket === serial.current)
          setError("无法读取账户状态，请重试。");
      }
    };
    void fetchStatus();
    window.addEventListener("focus", fetchStatus);
    const interval =
      view.status === "pending"
        ? window.setInterval(fetchStatus, 1500)
        : undefined;
    const expiry =
      view.status === "signedIn"
        ? window.setTimeout(
            fetchStatus,
            Math.min(
              2147483647,
              Math.max(1000, view.expiresAt * 1000 - Date.now() + 100),
            ),
          )
        : undefined;
    return () => {
      active = false;
      window.removeEventListener("focus", fetchStatus);
      if (interval !== undefined) window.clearInterval(interval);
      if (expiry !== undefined) window.clearTimeout(expiry);
    };
  }, [request, view.status, view.status === "signedIn" ? view.expiresAt : 0]);

  async function act(action: NAccountAction) {
    if (!request || inFlight.current) return;
    inFlight.current = true;
    serial.current++;
    setBusy(true);
    setError("");
    try {
      const updated = await request(action);
      setView(updated);
    } catch (cause) {
      setError(
        typeof cause === "string" ? cause : "无法完成账户操作，请重试。",
      );
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  if (!request) return null;
  const action = accountAction(view.status);
  const title = view.status === "signedIn" ? view.name : "账户登录";
  const detail = error
    ? error
    : view.status === "unconfigured"
      ? "这个版本还没配置 Beaver 的 NAccount 客户端，暂时无法登录。"
      : view.status === "pending"
        ? "请在默认浏览器完成授权，然后返回 Beaver。"
        : view.status === "failed"
          ? view.message
          : view.status === "signedIn"
            ? "已登录 NAccount。退出只会清除本机记录，不会退出浏览器。"
            : "使用 NAccount 登录。未登录也可以继续使用本地项目。";

  return (
    <>
      <button
        ref={trigger}
        className="rail-item naccount-trigger"
        type="button"
        aria-haspopup="dialog"
        aria-label="NAccount 账户"
        title={title}
        onClick={() => dialog.current?.showModal()}
      >
        <span className="rail-icon">
          <Icon name="account" />
        </span>
        <span className="rail-label naccount-label">{title}</span>
      </button>
      <dialog
        ref={dialog}
        className="naccount-dialog"
        aria-labelledby="naccount-title"
        onClose={() => trigger.current?.focus()}
      >
        <header className="naccount-header">
          <h2 id="naccount-title">NAccount 账户</h2>
          <button
            type="button"
            className="shell-icon-button"
            aria-label="关闭账户窗口"
            onClick={() => dialog.current?.close()}
          >
            <Icon name="close" />
          </button>
        </header>
        {view.status === "signedIn" && (
          <strong className="naccount-name">{view.name}</strong>
        )}
        <p role="status">{detail}</p>
        <div className="naccount-actions">
          {action && (
            <button
              type="button"
              className="shell-icon-button naccount-action"
              disabled={busy}
              onClick={() => void act(action.action)}
            >
              {action.label}
            </button>
          )}
          {error && view.status === "unconfigured" && (
            <button
              type="button"
              className="shell-icon-button naccount-action"
              disabled={busy}
              onClick={() => void act("status")}
            >
              重试读取
            </button>
          )}
          {error && view.status !== "signedIn" && (
            <button
              type="button"
              className="shell-icon-button naccount-action"
              disabled={busy}
              onClick={() => void act("logout")}
            >
              清除本机账户记录
            </button>
          )}
        </div>
      </dialog>
    </>
  );
}
