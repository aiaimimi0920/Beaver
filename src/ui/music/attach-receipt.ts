import { z } from "zod";

const hash = z.string().regex(/^[a-f0-9]{64}$/);
const paths = [
  "project.godot",
  "export_presets.cfg",
  "addons/beaver_music/startup.tscn",
  "addons/beaver_music/player.gd",
  "addons/beaver_music/beaver_music.gdextension",
  "addons/beaver_music/beaver_music_godot.dll",
] as const;
const receipt = z.object({
  id: z.uuid(),
  projectId: z.string(),
  title: z.string(),
  prompt: z.enum(["人工接入游戏配乐", "人工接入开场演奏"]),
  status: z.literal("completed"),
  baseline: z.record(z.string(), hash),
  changes: z
    .array(
      z.object({
        path: z.enum(paths),
        before: hash.optional(),
        after: hash,
      }),
    )
    .max(paths.length),
});

export function verifyAttach(
  input: {
    id: string;
    path: string;
    revision: string;
    mode?: "score" | "take";
  },
  reply: unknown,
) {
  const parsed = receipt.safeParse(reply);
  if (parsed.success) {
    const { projectId, title, prompt, baseline, changes } = parsed.data;
    const replay = input.mode === "take";
    const action = replay ? "接入开场演奏" : "接入游戏配乐";
    const changed = new Set(changes.map((item) => item.path));
    if (
      input.id === projectId &&
      input.path.endsWith(replay ? ".btake" : ".bmus") &&
      title === `${action} · ${input.path}` &&
      prompt === `人工${action}` &&
      (!replay || !changed.has("export_presets.cfg")) &&
      baseline[input.path] === input.revision &&
      changed.size === changes.length &&
      changes.every(
        ({ path, before, after }) =>
          before === baseline[path] && before !== after,
      ) &&
      paths.every(
        (path) =>
          path === "export_presets.cfg" ||
          changed.has(path) ||
          Object.hasOwn(baseline, path),
      )
    )
      return;
  }
  throw new Error("无法核对配乐接入回执，请先检查任务记录和项目文件。");
}
