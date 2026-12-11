# 脸颊边流实验（未采用为默认）

用户希望参考银狼的连续走线，并以游戏里的动态光照为最终判据。这里归档能重跑的实验代码和失败证据，不包含参考模型、截图、生成网格或原生工具收据。正常生成入口不会加载此目录；当前默认仍使用已经验收的方案。

## 重跑与范围

- **coarse-cage-strip.patch** 包含实验版生成器与接缝测试。由仓库根执行 `git apply --check examples/head-generation/experiments/cheek-edge-flow/coarse-cage-strip.patch`。只在隔离副本执行 `git apply`，再走常规原生生成入口。
- Blender 探针用 `blender -b --python-exit-code 1 --python SCRIPT -- INPUT...`。**verify_coarse_strip.py** 取基线和候选 runtime BLEND；**surface_follow_*.py** 另取输出 JSON 文件名；**equal_arc_*.py** 取已验收 editable BLEND 与输出 JSON，并检查实际相邻四边面。后者顶点编号绑定基线 bac207d，不是通用补丁。
- **measure_named_rails.py** 用 Python/NumPy，取双向 editable 探针的 JSON 输出。固定横纵走线，沿折线按 4/8 mm 等距量角，不把三角化的对角线当作原走线，也不拟合掉折角。
- **export_mesh_measurements.py** 取 runtime BLEND、输出 JSON。**measure_jaw_outline.py** 取基线、候选、已获权参考三份测量 JSON；参考转换采用当时对比台的朝向。模型均由使用者本地提供。
- **side_chart_probe.py** 和 **side_chart_rejections.py** 从仓库根运行，取 runtime BLEND 及其同目录生成报告；**local_edge_collapse.py** 取 runtime BLEND。**anchor_falloff_probe.py** 取 runtime BLEND、输出 JSON、候选 Python；**anchor_falloff_batch.py** 取 runtime BLEND、平滑候选 Python、输出 JSON；该 JSON 可作为 **boundary_fan_patch.py** 的第二个输入。只在临时目录写探针结果。

## 未采用的原因

| 实验 | 实际结果 | 未采用原因 |
| --- | --- | --- |
| 侧脸重新采样 / 端点折叠 | 侧脸网格超出双姿势 0.75 mm 约束；保守端点折叠只少 8 面 | 形状回退或视觉变化不够 |
| 下颌定位初版 / 局部外缘重布 | 固定中心但第一案出现 53.69° 尖折；外缘重布只少 4 面 | 轮廓尖折或对密线没有实质改善。后来通过的下颌造型仍在默认代码中 |
| 生成器粗网格带 | 导出少 122 三角面，横向续线 P90 14.36°→22.60°、纵向 11.98°→15.66°；局部最大偏离原表面约 2.42 mm | 变稀不等于走线顺；没有翻面也不足以接收 |
| 表面跟随及双向调整 | 仅纵向最明显改善，横向反而更折；不限制瘦面时双向能改善，但出现更多短瘦面；加形状门槛后横向 P90 仍约 16.13–16.68° | 中性姿势原型，未通过双向及质量门槛 |
| 已锁接缝的等弧长横纵轨 | 保守案横向 P90 36.20°→32.02°，但纵向最坏 11.70°→17.47°。以 4/8 mm 固定物理弦复核全强度方案，同样有纵向退化 | 折角从一组线转移到另一组线；不是三角化测量误差 |

下一轮应连着过渡带整体构造。同一共享内接点随两边一起移动，不可让两块面各自求解。锁住眼口环、真实下颌外缘、耳根焊接线和造型要求的折痕；标记并跟踪跨旧接缝的横纵线。中性几何先过关，再用相同相机和姿势分别检查线框、导入法线、灰模定向光、生产 SDF 光照，最后检查表情和打包。

## 跨过渡带的后续试验

**shared_transition_probe.py** 取 bac207d 的 editable BLEND 与输出 JSON，用实际相邻的 4×6 个四边形一起计算，把旧侧边接点纳入可移动内点，保留外边界和已有标记。位移预算 0.75 mm、横向权重 0.25 时，4 mm 弦的横向折角 P90 34.68°→31.65°、纵向 11.52°→10.15°，横向最坏点仍 37.08°，纵向最坏 11.73°→10.69°。8 mm 弦亦未变差。这里是 Blender 作者笼的中性几何探针，不是运行时模型、光照或发布验证。默认不接入生成路径。下一步先定位没动的最坏横向点是否属于保护边界，再决定生成器的过渡范围。
