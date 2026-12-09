# 创作引擎：从需求到验收的回归

以“做一个按键后打开、重复按键仍保持打开的机关”为最小场景。验证真实任务状态与数据交接，不用替代图、生成日志或模型说明充当成品验收。

| 阶段 | 应看到的行为 |
|---|---|
| 审阅规划 | 可查看新增对象、各层任务、依赖、验收标准和假设来源。采纳只更新草稿，不会提交和执行。草稿版本变化后，过期提案可放弃，保留当下草稿和输入，不自动重跑。 |
| 保存并交给执行 | 原始目标、总体验收和明确的用户回答进入实际执行定义；精修自身的验收标准不被总体验收覆盖。同一中修的上下文不重复附到每个精修。不能完整保留时明确报错，不裁掉用户要求。 |
| 恢复执行 | 已完成的模型改动得到保存。若 Godot 确认未启动，显示具体失败并允许手动重试；若无法确认进程已停，继续保留写入权，不自动重跑。 |
| 读取检查结果 | 后续进度日志不会挤掉首个脚本错误；能确定源文件时显示项目内路径和行号。GUT 缺失或损坏时不会把环境错误当成检查通过。 |
| 验收候选 | 审阅后若候选依赖的保留检查点丢失或损坏，阻止发布并指向文件；恢复文件后可重试。已完成的历史回执仍可读。 |

## 复跑

从仓库根目录安装锁定的开发依赖后，使用以下定向命令：

```powershell
npm run build:native:ui
node --import tsx --test tests/object-task-planning-proposal-ui.test.ts
cargo test --locked -p beaver-core --lib -- object_task_planning object_attempt_godot publication_ godot_diagnostics validation::code
cargo test --locked -p beaver-core --test creation_engine_handoff
```

交接测试实际创建临时项目存储并提交、准备和重开同一任务；规划返回使用确定性夹具。测试不调用外部模型、不启动正式项目、不发布。不应将它解释为真实模型生成、Godot 现场交互或成品质量通过。对应规则见[创作框架设计](OBJECT-CREATION-FRAMEWORK-DESIGN.md)。
