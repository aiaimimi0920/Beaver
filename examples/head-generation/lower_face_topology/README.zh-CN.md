# 下半脸拓扑重建与可执行网格质量度量切片

本目录为 Beaver `examples/head-generation` 下的增量验证切片，专注解决 `checkpoints/current/shell.py` 在**嘴角到下巴**及**下巴底面**处边流直贯导致的局部过密、面积跳变和狭长退化问题。

## 范围与边界

- **仅作用于下半脸壳体控制笼（`y <= 1.5990`）**：保持上脸网格、眼眶插片、耳根边界（`h in [0.25, 0.53]`）和 `face_side_crease`（`q = 0.94`, `h >= 0.06`）连续，不碰头发、颈部、身体，不改 `checkpoints/current/`、生产代码或私有素材。
- **直接构造于 Beaver 自有解析曲面**：不使用贴面投射 / Shrinkwrap 作为主方案；通过口周同心环（Zone 1）、嘴角绕下巴弧带（Zone 2）、下颌轮廓与全四边 3-to-1 降阶结构（Zone 3）以及精简 1-edge 下巴底面（Zone 4）直接重建四边边流，允许增删与参数域松弛顶点，再按 Beaver 解析场求值。
- **未包含项**：`MouthOpen` / `blink` 形变权重在重建新拓扑上的重采样与完整 Godot/SDF 展示台运行时验证留作后续步骤。

## 固定本地夹具（Fixtures）

1. `retained_baseline`：`checkpoints/current/face_style.json`。
2. `faye_straight_tapered`：基于 `face_library/presets.json` (`straight-tapered`) + `mouth_library/presets.json` (`lip-band`) + `faye-face-demo/controls.json` 合并生成的本地样式夹具，不依赖任何私有 `.blend` 或第三方参考模型。

## 文件说明

- `fixtures.py`：固定本地夹具加载、纯 Python 解析曲面求值器及基线控制笼构造。
- `metrics.py`：可执行网格质量度量（非流形边、孤立点、零面积、法线方向、极点价数、面积 CV / 最大最小比、长宽比 p95/max、区域面密度与轮廓误差）。
- `topology.py`：重建后的全四边下半脸边流构造（纯 Python 控制笼 + Blender 接入函数）。
- `blender_verify.py`：在 Blender 4.3.2 中分别运行基线与重建方案（含 `SUBSURF`、`crease_rules`、`ears.fit_ear_roots`、`mouth.validate_oral_clearance`），导出对照报告与正/斜 45°/侧 90°/下半脸特写三视图。
- `test_lower_face_topology.py`：纯 Python 回归与负例单测。

## 验证命令

```powershell
# 纯 Python 单元测试
C:\Users\mjc\BeaverWorkspace\tools\python312\python.exe -m unittest discover -s examples/head-generation/lower_face_topology -p "test_*.py" -v

# Blender 4.3.2 完整评估与三视图渲染
C:\Users\mjc\BeaverWorkspace\tools\blender-4.3.2-windows-x64\blender.exe --background --factory-startup --python examples/head-generation/lower_face_topology/blender_verify.py -- --out output/lower-face-topology-review
```
