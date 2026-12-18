"""Local three-way comparison of the untouched, matched contour captures."""

import argparse
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from PIL import Image
from taper_sheet import PANE, SIDES, STYLE
from taper_sheet import sources as ear_sources
from taper_sheet import window as ear_window

SHEET = "脸廓与双耳同机位对照.html"
COLUMNS = (("本轮", "bands155"), ("上一版", "bands153"), ("银狼", "本机静态参考"))
VIEWS = {
    "pair": (
        "两处对照",
        "上排隐藏双耳看脸廓，下排放大耳垂后方。留意耳朵外侧还能看到多少侧脸。",
    ),
    "face_skin": ("正面无耳", "只隐藏耳朵的三角面，保留和耳根相连的脸颊。"),
    "face": ("正面带耳", "顺着太阳穴到下颌看脸颊的弧线和耳垂的位置。"),
    "face_quad": ("正面布线", "隐藏双耳。沿脸颊外缘看边线如何收进下颌。"),
    "face_normals": ("原法线", "隐藏双耳。使用各自导出的顶点法线，检查侧脸明暗过渡。"),
    "rear": ("耳后白模", "后斜 123° / −9°。看耳垂与后方侧脸的前后层次。"),
    "rear_tri": (
        "耳后三角面",
        "后斜 123° / −9°。两侧都显示实际导出三角面，包括切分线。",
    ),
    "rear_quad": ("耳后四边面", "后斜 123° / −9°。看下颌的面带如何接到耳背。"),
    "rear_skin": ("耳后无耳", "同一机位隐藏耳朵。看露出的侧脸和耳后接缝。"),
    "profile_clay": ("整耳侧面", "正侧 90°。用上半耳作定位，比较耳轮下段的收束。"),
    "taper_clay": ("下半耳", "正侧 90°。看耳轮在贴近耳垂时有没有突然凸出。"),
    "taper": ("下半耳布线", "正侧 90°。对照耳轮下段的纵向转弯和横向厚度。"),
    "front_clay": ("耳垂正视", "正面 0°。看耳垂从脸颊后侧露出的形状。"),
    "return": ("后耳根", "后斜 135°。看耳垂背面折回侧脸的转角。"),
}
EXTRA = """
header nav a,aside nav a{white-space:nowrap}
figure a{position:relative;max-width:calc(var(--height) * var(--ratio));margin-inline:auto}
figure a span{position:absolute;left:8px;top:8px;padding:3px 8px;
  color:#d5e5f4;border-radius:4px;background:#0a1322ce;font-size:12px}
figure:first-of-type{border-color:#428675}
figure h2{font-size:16px}
section.pair a{--height:43vh}section.pair a+a{--height:28vh}
section:not(.pair) a{--height:66vh}
@media(min-width:1000px) and (max-height:890px){
  section.pair a{--height:39vh}section.pair a+a{--height:24vh}
  figure a span{font-size:11px;top:5px;left:5px;padding:2px 6px}
  label,label.side{font-size:13px;padding:4px 10px}
}
@media(max-width:850px){footer,aside,nav{gap:6px}section{gap:6px}figure a span{font-size:11px}}
"""


def sources(side, key):
    if key.startswith("face"):
        suffix = key[4:]
        return "contour_front" + suffix, "contour_silver" + suffix
    if key.startswith("rear"):
        base = "reveal_" + side
        return base + key[4:], base + "_silver" + key[4:]
    return ear_sources(side, key)


def window(side, key, inset=False):
    if key.startswith("face"):
        return (30, 163, 907, 806)
    if key.startswith("rear"):
        if inset:
            return (263 if side == "right" else 308, 559, 396, 233)
        return (225 if side == "right" else 292, 323, 450, 495)
    return ear_window(side, key)


def paired_views(shots):
    """Check all of A, not just the portion displayed by the HTML."""
    checks = []
    for side in SIDES:
        for key in VIEWS:
            if key == "pair" or (side == "left" and key.startswith("face")):
                continue
            names = sources(side, key)
            panels = []
            for name in names:
                with Image.open(shots / (name + ".png")) as im:
                    if im.size != (1900, 1080):
                        raise ValueError(f"Unexpected resolution: {name}")
                    p = np.asarray(im.convert("RGB"))[149:984]
                    panels.append(p[:, 17:950])
                    if p[:, 950:1883].std() < 12:
                        raise ValueError(f"Missing comparison pane: {name}")
            if not np.array_equal(*panels) or panels[0].std() < 12:
                raise ValueError(f"Missing or mismatched candidate pane: {names}")
            checks.append(
                {"view": key, "sources": list(names), "xywh": list(window(side, key))}
            )
    return checks


def viewport(side, key, column, caption=""):
    x, y, w, h = window(side, key, bool(caption))
    x += PANE if column else 0
    file = sources(side, key)[int(column == 2)]
    path = f"审核示例/{file}.png"
    label = f"{COLUMNS[column][0]} · {VIEWS[key][0]}"
    tag = f"<span>{caption}</span>" if caption else ""
    return f"""<a href="{path}" title="打开完整对照：{label}" style="--ratio:{w / h:.8f}">
<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{label}" viewBox="{x} {y} {w} {h}">
<image width="1900" height="1080" href="{path}"/></svg>{tag}</a>"""


def render():
    options, panels, rules = [], [], []
    for group, items in (
        ("side", SIDES),
        ("view", {k: n[0] for k, n in VIEWS.items()}),
    ):
        if group == "view":
            options.append("<i></i>")
        for idx, (key, caption) in enumerate(items.items()):
            checked = ' checked="checked"' if not idx else ""
            options.append(
                f'<input type="radio" name="{group}" id="{key}"{checked}/>'
                f'<label for="{key}" class="{group}">{caption}</label>'
            )
    for side, ear in SIDES.items():
        for key, (title, note) in VIEWS.items():
            rules.append(
                f"#{side}:checked~#{key}:checked~.{side}.{key}{{display:grid}}"
            )
            label = "正面" if key.startswith("face") else ear
            panels.append(f"""<section class="{side} {key}" aria-label="{ear} · {title}">
<aside><strong>{label}</strong>{note}<nav>
<a href="审核示例/contour_npr.png">正面材质</a>
<a href="审核示例/reveal_{side}_npr.png">耳后材质</a>
<a href="审核示例/caps_{side}_taper_npr.png">耳侧材质</a></nav></aside>""")
            for column, (name, tag) in enumerate(COLUMNS):
                panels.append(f"<figure><h2>{name}<small>{tag}</small></h2>")
                if key == "pair":
                    panels.append(viewport(side, "face_skin", column, "正面 · 无耳"))
                    panels.append(viewport(side, "rear_tri", column, f"{ear} · 后斜"))
                else:
                    panels.append(viewport(side, key, column))
                panels.append("</figure>")
            panels.append("</section>")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file:"/>
<title>脸廓与双耳 · bands155 同机位对照</title><style>{STYLE}{EXTRA}{"".join(rules)}</style></head>
<body><header><div><b>BEAVER / FACE REVIEW</b><h1>脸颊弧线与耳后衔接</h1></div>
<nav><a href="审核示例/overview.png">四视图</a><a href="审核示例/contour_support.png">改动范围</a>
<a href="审核示例/contour_pose.png">闭眼张嘴</a><a href="审核示例/front_hair.png">带发效果</a></nav></header>
<main>{"".join(options)}{"".join(panels)}</main>
<footer><span>左右按正视画面区分。按脸高、鼻尖和中线对齐，没有单独缩放耳朵。</span>
<span>点图打开完整双窗原图。银狼的四边面为三角网推断配对。</span></footer></body></html>
"""


def check(page, shots):
    doc = ElementTree.fromstring(page.split("\n", 1)[1])
    assert [s.get("id") for s in doc.findall(".//input[@checked]")] == ["right", "pair"]
    assert len(doc.findall(".//section")) == len(SIDES) * len(VIEWS)
    for link in doc.findall(".//*[@href]"):
        file = Path(link.attrib["href"])
        assert file.parent == Path("审核示例") and (shots / file.name).stat().st_size
    return paired_views(shots)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="directory containing 审核示例/")
    folder = parser.parse_args().folder
    page = render()
    pairs = check(page, folder / "审核示例")
    with (folder / SHEET).open("x", encoding="utf-8", newline="\n") as out:
        out.write(page)
    print("MATCHED_CONTOUR_CAMERAS", len(pairs))
