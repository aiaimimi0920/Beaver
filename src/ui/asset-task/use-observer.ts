import { useCallback, useEffect, useRef, useState } from "react";
import type {
  AssetFrame,
  ObserverStatus,
  ObserverView,
} from "../../shared/asset-task";
import { assetUrl, call } from "../api";
import { errorMessage } from "../notification-state";
import { defaultView, LatestView, newerFrame } from "./preview-controls";
import {
  disconnectedObserverStatus,
  presentObserverStatus,
  type ObserverPresentation,
} from "./observer-presentation";

export interface DisplayedFrame {
  frame: AssetFrame;
  url: string;
}

export function useObserver(id: string, finished: boolean) {
  const [status, setStatus] = useState<ObserverPresentation | null>(null);
  const statusRef = useRef<ObserverPresentation | null>(null);
  const [display, setDisplay] = useState<DisplayedFrame | null>(null);
  const [error, setError] = useState("");
  const errorRef = useRef("");
  const view = useRef<ObserverView>({ ...defaultView });
  const queue = useRef<LatestView | null>(null);
  const session = useRef("");

  const publishStatus = useCallback((next: ObserverPresentation | null) => {
    if (statusRef.current === next) return;
    statusRef.current = next;
    setStatus(next);
  }, []);
  const publishError = useCallback((next: string) => {
    if (errorRef.current === next) return;
    errorRef.current = next;
    setError(next);
  }, []);
  useEffect(() => {
    publishStatus(null);
    publishError("");
    if (finished) return;
    let stopped = false;
    let visible = !document.hidden;
    let visibilityEpoch = 0;
    let polling = false;
    let timer = 0;
    let last: DisplayedFrame | null = null;
    let abort = new AbortController();
    const isVisible = () => !stopped && visible && !document.hidden;
    const subscriber = `window-${id}`;
    const poll = async () => {
      if (!isVisible() || polling) return;
      polling = true;
      const epoch = visibilityEpoch;
      const current = () => isVisible() && epoch === visibilityEpoch;
      let connected = false;
      try {
        const next = await call<ObserverStatus>("assetTask.status", {
          id,
          subscriber,
        });
        if (!current()) return;
        publishStatus(presentObserverStatus(statusRef.current, next));
        connected = next.connected;
        if (next.connected && next.sessionId && next.view) {
          if (session.current !== next.sessionId) {
            session.current = next.sessionId;
            view.current = next.view;
            queue.current?.dispose();
            const sessionId = next.sessionId;
            queue.current = new LatestView(
              (target) =>
                call("assetTask.view", { id, sessionId, view: target }),
              (failure) => publishError(errorMessage(failure)),
            );
          } else if (next.view.seq > view.current.seq) view.current = next.view;
        } else {
          queue.current?.dispose();
          queue.current = null;
          session.current = "";
        }
        const frame = next.frame;
        if (
          next.connected &&
          frame &&
          frame.sessionId === next.sessionId &&
          frame.generation === next.generation &&
          newerFrame(last?.frame, frame)
        ) {
          const response = await fetch(
            assetUrl(
              "asset-task",
              `${id}/${frame.sessionId}/frames/${frame.id}`,
            ),
            { signal: abort.signal, cache: "no-store" },
          );
          if (!response.ok) throw new Error("画面已更新，正在获取下一帧");
          const blob = await response.blob();
          if (!current()) return;
          if (blob.size > 4 * 1024 * 1024) throw new Error("预览超过大小限制");
          const url = URL.createObjectURL(blob);
          try {
            const image = new Image();
            image.src = url;
            await image.decode();
            if (
              image.naturalWidth !== frame.width ||
              image.naturalHeight !== frame.height
            )
              throw new Error("画面尺寸与元数据不一致");
            if (!current()) {
              URL.revokeObjectURL(url);
              return;
            }
            const previous = last;
            last = { frame, url };
            setDisplay(last);
            if (previous) URL.revokeObjectURL(previous.url);
          } catch (failure) {
            URL.revokeObjectURL(url);
            throw failure;
          }
        }
        publishError("");
      } catch (failure) {
        if (current()) {
          publishError(errorMessage(failure));
          // A rotated frame cache or decode failure does not disconnect the view channel.
          if (!connected) {
            publishStatus(disconnectedObserverStatus(statusRef.current));
            queue.current?.dispose();
            queue.current = null;
            session.current = "";
          }
        }
      } finally {
        polling = false;
        if (stopped) {
          void call("assetTask.status", {
            id,
            subscriber,
            release: true,
          }).catch(() => {});
        } else if (isVisible()) {
          if (epoch === visibilityEpoch)
            timer = window.setTimeout(() => void poll(), 250);
          else void poll();
        }
      }
    };
    const visibilityChanged = () => {
      const next = !document.hidden;
      if (next === visible) return;
      visible = next;
      visibilityEpoch++;
      window.clearTimeout(timer);
      if (visible) void poll();
      else {
        // Keep the current image and let this observer's lease expire. A
        // hidden window must not cancel an explicit capture or another lease.
        abort.abort();
        abort = new AbortController();
        publishStatus(disconnectedObserverStatus(statusRef.current));
      }
    };
    document.addEventListener("visibilitychange", visibilityChanged);
    void poll();
    return () => {
      stopped = true;
      document.removeEventListener("visibilitychange", visibilityChanged);
      window.clearTimeout(timer);
      abort.abort();
      queue.current?.dispose();
      queue.current = null;
      session.current = "";
      if (last) URL.revokeObjectURL(last.url);
      setDisplay(null);
      void call("assetTask.status", { id, subscriber, release: true }).catch(
        () => {},
      );
    };
  }, [id, finished, publishStatus, publishError]);
  const changeView = useCallback((next: ObserverView) => {
    if (!queue.current) return;
    const target = { ...next, seq: view.current.seq + 1 };
    view.current = target;
    queue.current?.set(target);
  }, []);
  return { status, display, error, view, changeView };
}
