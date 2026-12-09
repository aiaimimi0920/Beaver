/** The old Electron provider discards unknown fields. Never forward a strict
 * steer to its resume-capable task.continue operation. */
export function dispatchLegacyCall<T>(
  api: { call(method: string, input: unknown): Promise<T> },
  method: string,
  input: unknown,
): Promise<T> {
  if (
    method === "task.continue" &&
    typeof input === "object" &&
    input !== null &&
    "steerOnly" in input &&
    input.steerOnly !== false
  ) {
    return Promise.reject(
      new Error(
        "旧版 Electron 不支持仅向运行中任务发送补充。本次未发送，也没有重启任务。请使用 Beaver 原生版本。",
      ),
    );
  }
  return api.call(method, input);
}
