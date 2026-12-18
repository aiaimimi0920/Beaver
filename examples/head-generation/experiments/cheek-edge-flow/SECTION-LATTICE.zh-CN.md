# 下巴到前颊的截面实验（2026-12-13，默认关闭）

两种布局都未通过。没有改变正式入口、手测台或导出后的 GLB。以桌面
`dot1211jawlandmark` 的 `semantic_face_export.glb` 为旧模型
（SHA-256 `5BDA4FF3E7B2C5DEA02938CEB0D07CF125F0A838F588263303B72378650919C5`）。
参考只用于本地观察和独立量测，不作为生成输入。参考只有三角面，不能据此
推断存在某个固定条数的四边面带。

## 改了什么

在生成请求中的 `shell.py` 完成原有轮廓拟合之后、笼网压缩、镜像和细分
之前，按真实有向共边找到稀疏下脸到完整嘴部行之间的过渡。保留原开边，
不新增外轮廓站点。以下编号是该选型压缩后的半笼网回读值，不用于生成。

- `--section-lattice extended`：将前颊、下颌支撑和底面接回区的 6 个面
  替换为 7 个四边面和 3 个过渡三角面。截面依次为 `8–13–25`、
  `9–360–26`、`359–14–358`。引入前后切向，改动一个原有内部点 14。
  半笼网 358/311 → 361/315 点/面。最短重建边 4.95 mm，仍保留
  45.23 mm 的原耳侧长跨度；近景扫光下，后颊到下颌出现更明显的平直亮暗分界。
- `--section-lattice anterior`：不动原点，包括底面、耳侧和原来的肩部。
  将共用 `13–14` 的两个面替换为 `8–9–358–13`、`13–358–26–25`、
  `9–14–26–358`。由相邻前颊行的弓高和后接点深度决定新支撑点，
  不是共线切边。半笼网 359/312 点/面。原 41.51 mm 跨边消失，
  重建边 10.88–31.07 mm。前颊改善局限于局部，耳下、下颌下方仍可见分段。
- 两版半笼网的 103 条开边及端点位置、折痕权重均与旧版一致。
  这不等于耳后组装和张嘴后的几何不变。原中心折线和导出的下巴中心吻合。

## 同条件实测

选型 `almond / angular-peaked / bowed-contour / short-rounded / lateral-elf / broad-blunt-chin`。
Blender 5.3 后台执行生成请求，直接读取 GLB 并与 runtime BLEND 逐角比对；
Godot 4.6 用中性脸高归一、同一正交相机和光源。正面、45°、90°、115°、
底面各拍白模和不透视线框，各 72 帧扫光，另拍 72 帧侧面近景和五组表情。
表中单位为度，每格为 P90 / 峰值。下颌取开边等弧距采样；普通边取下颊
未标记共享边的几何二面角。两者不等同，参考也不提供同一套边标签。

| X 正侧 | 4 mm | 8 mm | 下颊普通边 |
| --- | --- | --- | --- |
| 旧版 | 5.2521 / 9.5941 | 7.8977 / 14.2608 | 11.23 / 29.31 |
| extended | 5.0546 / 9.5952 | 7.9063 / 14.2651 | 10.90 / 32.29 |
| anterior | 5.3263 / 9.5936 | 7.8949 / 14.2594 | 10.80 / 28.91 |
| 本地参考 | 5.7744 / 8.7515 | 7.3245 / 9.0360 | — |

- X 负侧 anterior 的 4 mm P90 同样由 5.2587 升至 5.3328。
  X 正侧 36–44 mm 窗口的 8 mm P90 / 峰值由 4.0728 / 4.2861 升至
  4.0938 / 4.3067。不能用全局峰值的微小下降抵消。新实验的审计按
  同位置逐窗检查，任一指标上升均记录，含浮点级变化，不把拒绝条数当质量分。
- 旧版 / extended / anterior 运行时点数 6277 / 6308 / 6287，
  面数 11322 / 11384 / 11342。每耳 15 条共边，各用两次；无非流形边。
  两版各自记录的耳根都落在导出点上，但相对旧版最大偏移 0.11392 /
  0.01918 mm。阶段回放逐点逐面复现 runtime BLEND。按旧表面顶点和
  三角形重心到新同分区表面单向距离，extended 在 `smooth_lobe_turn`
  前后的保护区最大差从 0.5825 增到 5.8966 mm，导出 6.2929 mm。
  anterior 对应为 0.0939、0.1091 和 0.7829 mm。不要与同分区双向
  最近**顶点**间距（分别 6.617 / 2.866 mm）混用。
- 两版 UVMap、UV2、DetailUV 最大逐角误差 2.99e-8 以内，法线分量误差
  6.26e-5 以内，三个形态键位移误差 0。中性、张嘴、左右闭眼和三组混合
  法线检查未见皮肤反向。整个三权重盒内未检出非正有向面积；变化面集内
  的最小相对有向面积由约 0.3114 分别降至 0.2291 / 0.2140。
  口眼等独立细节的同分区最近顶点偏差小于 0.0001 mm，但含法线、UV
  和形态键的完整逐角属性分别有 346 / 694 个三角形不完全相同。
  以上不是自交检查，也不是宣称所有表情无损。

## 复测

在本目录用带 SciPy 的 Python 运行，`HEAD_DIR` 指向 `examples/head-generation`，
`MODEL` 是有前序资产的工作区。两次使用不同的实验前缀和空输出目录。

```text
python build_authored_jaw_request.py --selection SELECTION_JSON --workspace MODEL --source-root HEAD_DIR --prefix assets/aster/general_face_eyes_comboTRIAL/ --output REQUEST.json --windows-compat --section-lattice anterior
blender -b --factory-startup --python-exit-code 1 -P probes/verify_section_lattice.py -- OLD_DIR TRIAL_DIR CAGE.json
blender -b --factory-startup --python-exit-code 1 -P probes/verify_ribbon_export.py -- OLD_DIR TRIAL_DIR LOCAL_REFERENCE_GLB AUDIT.json
blender -b --factory-startup --python-exit-code 1 -P probes/trace_jaw_stages.py -- OLD_DIR OLD_PLAN TRIAL_DIR TRIAL_PLAN TRACE.json
```

生成请求须先用正常 Blender 工作流执行，再运行三个探针。
`verify_section_lattice.py` 还从旧可编辑半笼网重建并验证缺面、塌边拒绝；
`verify_ribbon_export.py` 成功写报告不代表通过，查 `numeric_rejections`。
离线捕获沿用 `README.zh-CN.md` 的 `capture_ribbon.gd` 流程，中列为候选。
下一步优先隔离耳侧拟合与内圈重分站，按固定耳根和接缝切线验证整个保护区，
再调整局部支撑带及张嘴形变。不要继续仅按单个尖角选方案。
