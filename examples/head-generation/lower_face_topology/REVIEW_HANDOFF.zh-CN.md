# Beaver 建模源码评审交接

评审范围是下半脸重拓扑与测量代码，不是已有角色模型的交付。产品基线是主干 `4fec2f920e856510eae6a7e22932e84ec35b7c59`，候选源码提交是 `dd0976a567907f65b01be063e763a434cd8ed6ba`。v9 未替换产品默认路径。

## 两条独立评审线

1. **可公开复现的 v9 实验**：从 [topology_v9.py](topology_v9.py)、[blender_compare_v9.py](blender_compare_v9.py)、[test_lower_face_v9.py](test_lower_face_v9.py) 开始。两套夹具都由仓内参数生成；即使夹具名称包含 Faye，也不是私人 Faye 模型。台式机干净副本的 Python 单测 20/20、有效行检查 0 违规；笔记本在 Blender 4.3.2 中报告 35/35 检查通过。请独立复跑，不把这些数字解释为生产验收。
2. **真实 Faye 的局部工作**：主干 [V204 回放说明](../../../scripts/faye/static_qa/V204_REPLAY.md) 与 [PR #71](https://github.com/aiaimimi0920/Beaver/pull/71) 涵盖先前静态嘴角补片和输出安全测试。真实模型、银狼参考、贴图和渲染不在此分支。不能由此断言整张脸、绑定、表情或引擎表现经过验证。

## 从仓库根目录复跑

```powershell
python -m unittest discover -s examples/head-generation/lower_face_topology -p "test_*.py" -v
blender --background --factory-startup --disable-autoexec --python examples/head-generation/lower_face_topology/blender_compare_v9.py -- --out output/lower-face-topology-v9-review
```

Blender 使用 4.3.2 或明确记录其他版本。先看报告中的原始数值和渲染，不只看汇总布尔值。评审重点：作者线框与运行三角是否分开测量；嘴角到下巴的疏密梯度是否真的改善；轮廓与侧面深度是否退化；两套样本是否足以支持结论；把实验接入真实模型前还缺哪些验证。

## 主干接手：真实 Faye 当前进度

- 日常开发以 Beaver 的 main 为准。W9 是可复跑的合成验证，不是可发布的 Faye 模型，也不更改默认生成方式。W7 代码已包含在 W9 中，不另作开发入口。
- 真实模型的最新可核对候选为 R3，候选与 V204 基线的最大表面偏差分别为 0.5864 mm（候选到基线）与 0.5752 mm（基线到候选）；验收上限为 0.45 mm。四个匹配视角的采样轮廓未移位，但满幅张嘴时最小三角角从 7.73° 降到 7.35°。这两项均未达标。
- 接手时保留原件，用相同的双向顶点与三角内部采样复跑 R3，定位最高偏差的局部面，再在独立副本中修复嘴角至下巴的贴合。先复验数值，后检查同角度线框和张嘴形变。R3 的真实模型、原始评审脚本与素材留在本地，不随 GitHub 推送。
- 从 [全脸共享密度实验 PR #58](https://github.com/aiaimimi0920/Beaver/pull/58) 抽取了可独立运行的[脸部边流提案与合成测试](../../../tools/shared_facial_rails/README.md)，默认不启用。其余会改变当前全脸生成方案的实验仍在 PR。分支 CI 通过不代表真实 Faye 的全脸、表情或引擎效果已经验收。
