// Offline release preparation for an existing, trusted Beaver export.
// Neither the game executable nor any code in its directory is run.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import {
  checkPacket,
  noticePacket,
  writePacket,
} from "./lib/music-game-notices";

function localDirectory(input: string) {
  assert(/^C:[\\/]/i.test(input), "需要本机 C 盘绝对目录");
  const dir = path.resolve(input);
  assert.equal(fs.realpathSync.native(dir), dir, "不接受重定向目录");
  assert(fs.lstatSync(dir).isDirectory(), "请指定普通目录");
  return dir;
}

function main() {
  const args = process.argv.slice(2);
  const [mode, source, hash, output] = args;
  assert(
    args.length === 4 &&
      (mode === "prepare" || mode === "check") &&
      source &&
      hash &&
      output,
    "用法：npm run music:notices -- prepare|check 导出目录 可信清单SHA256 输出父目录或已有许可目录",
  );
  const root = localDirectory(source);
  const dir = localDirectory(output);
  const relative = path.relative(root, dir);
  assert(
    relative === ".." || relative.startsWith(".." + path.sep),
    "许可目录必须位于原导出目录之外",
  );
  const packet = noticePacket(root, hash);
  if (mode === "check") {
    checkPacket(dir, packet);
    console.log("许可材料与交付文件一致：", dir);
  } else {
    console.log("已生成并核对许可材料：", writePacket(dir, packet));
  }
  console.log("仅核对宿主和音乐插件声明，未验证商业权利或运行行为。");
}

main();
