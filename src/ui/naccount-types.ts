export type NAccountAction = "status" | "start" | "cancel" | "logout";
export type NAccountStatus =
  | { status: "unconfigured" | "signedOut" | "pending" }
  | { status: "signedIn"; name: string; expiresAt: number }
  | { status: "failed"; message: string };

export function accountAction(status: NAccountStatus["status"]) {
  switch (status) {
    case "signedOut":
    case "failed":
      return {
        label: status === "failed" ? "重试登录" : "在浏览器中登录",
        action: "start",
      } as const;
    case "pending":
      return { label: "取消登录", action: "cancel" } as const;
    case "signedIn":
      return { label: "退出本机登录", action: "logout" } as const;
    default:
      return null;
  }
}
