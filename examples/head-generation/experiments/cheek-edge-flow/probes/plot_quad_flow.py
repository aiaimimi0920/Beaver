"""Make local-only plates of the complete reference and the registered fork04 view."""

import json
import sys
from pathlib import Path

import numpy as np

from quad_flow_audit import beaver, reference
from quad_projection import CHIN, draw_surface, sheet


def main(src, prior, trace, dst):
    dst.mkdir(exist_ok=False)
    ref, confirmed, rs = reference(src)
    span, old_marks, ss = beaver(prior, False)
    fork, poles, bs = beaver(trace)
    if not np.array_equal(span[0][span[3][:2]], fork[0][fork[3][:2]]):
        raise ValueError("The first two rails changed")
    with (dst / "audit.json").open("x", encoding="utf-8") as file:
        json.dump(
            {"reference": rs, "span01": ss, "fork04": bs},
            file,
            indent=2,
            allow_nan=False,
        )

    def plot(data, spec=CHIN, size=920, *, raw=False, flow=False, marks=(), cells=None):
        p, f, q, rows, posts = data
        return draw_surface(
            p,
            f,
            q if cells is None else cells,
            spec,
            size,
            rows if flow else (),
            posts if flow else (),
            marks,
            raw,
        )

    views = [
        ("正面", 0, 0),
        ("斜侧", 45, 0),
        ("侧面", 90, 0),
        ("后侧", 115, 0),
        ("底面", 0, -90),
        ("仰视", 30, -40),
        ("另一侧", -90, 0),
        ("背面", 180, 0),
        ("俯视", 0, 90),
    ]
    panels = []
    for i, (name, yaw, pitch) in enumerate(views):
        view = (yaw, pitch, 1.38 / 1.26, 0, 0)
        img = plot(ref, view, 1200)
        img.save(dst / f"view-{i}.png")
        panels.append((name, img.resize((640, 640))))
    sheet(
        panels,
        3,
        "银狼   /   全脸四边面推断",
        f"仅绘制 {rs['chosen']} 个候选四边格的边界。{rs['unpaired']} 个未配对三角面保留表面遮挡，不补线。各视图使用同一比例。",
    ).save(dst / "atlas.png")
    sheet(
        [
            ("原始三角网", plot(ref, raw=True)),
            ("去掉配对切分线", plot(ref)),
            ("两种连接方式、五组目标均一致的格子", plot(ref, cells=confirmed)),
            ("沿四边格追踪，未拟合曲线", plot(ref, flow=True)),
        ],
        2,
        "银狼   /   对照原标注机位",
        "水平 30°，仰视 40°。红色沿颊面走向，黄色横跨面带。只画实际直边，不用曲线插值。",
    ).save(dst / "marked.png")
    close = (30, -40, 0.222, 0.104, -0.257)
    chin = (30, -40, 0.145, 0.125, -0.264)
    sheet(
        [
            (
                "span01   /   原手测版",
                plot(span, chin, 800, flow=True, marks=old_marks),
            ),
            ("fork04   /   上轮候选", plot(fork, chin, 800, flow=True, marks=poles)),
        ],
        2,
        "Beaver   /   哪些线真的改了？",
        "上、中两排逐点重合。下排改接后，原二价点变成三价，中排末端也从四价变成三价。",
    ).save(dst / "changes.png")
    sheet(
        [
            ("银狼   /   原图红线区域", plot(ref, close, 880, flow=True)),
            (
                "Beaver   /   fork04 实际四边格",
                plot(fork, close, 880, flow=True, marks=poles),
            ),
        ],
        2,
        "同一机位放大   /   顺着一排边走，不能在岔口换道",
        "红线为相邻三排，黄线为四个横截站，浅色点标出 Beaver 局部非四价点。两张脸的端点不作一一对应。",
    ).save(dst / "flow.png")
    sheet(
        [
            ("银狼   /   候选四边网", plot(ref)),
            ("Beaver   /   导出中可追溯的四边网", plot(fork)),
        ],
        2,
        "去掉切分线后   /   同角度、同缩放、同一中性脸高",
        "银狼按原始拆点配对。Beaver 从生成时的四边面追到 GLB；没有来源证据的区域不猜线。",
    ).save(dst / "clean.png")
    print("QUAD_FLOW", rs["stable"], rs["checked"], bs["quads"], bs["checked"])


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
