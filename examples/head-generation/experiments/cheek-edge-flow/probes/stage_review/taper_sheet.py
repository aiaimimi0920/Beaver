"""An offline triptych of unchanged Godot viewport captures; no model inputs."""

import argparse
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from PIL import Image

SHEET = "双耳下半部同机位对照.html"
SIDES = {"right": "右耳", "left": "左耳"}
VIEWS = {
    "taper_clay": ("下半耳白模", "正侧 90° · 看耳轮下段怎样收进耳垂。"),
    "taper": (
        "下半耳布线",
        "正侧 90° · 沿纵向面带看转弯，再横看耳碗和外缘怎样接起来。",
    ),
    "profile_clay": ("整耳白模", "正侧 90° · 用上半耳作定位，比较下半耳的比例。"),
    "profile": ("整耳布线", "正侧 90° · 上半耳和两端接缝保持原位。"),
    "lobe": ("斜看耳垂", "斜下方 48° / −9° · 看底面是否还有厚度。"),
    "front_clay": ("正视耳垂", "正面 0° · 看耳垂在脸颊后侧露出的宽度。"),
    "lower_clay": ("下耳根", "正侧 90° · 放大看贴脸处的折影和回折。"),
    "return": ("后耳根", "后斜 135° · 看耳背下端和脸颊的衔接。"),
    "upper": ("上耳根", "正侧 90° · 对照未动的上端轮廓和接线。"),
}
PANE = 933
STYLE = """
:root{color-scheme:dark;--mint:#77e1cc}
*{box-sizing:border-box}
body{max-width:1640px;margin:auto;padding:2.5vh 3vw;background:#101926;
  color:#e7f2fe;font:15px/1.5 "Microsoft YaHei UI",sans-serif}
header,footer,nav,h2,aside{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header,h2,footer{justify-content:space-between}
b{color:var(--mint);letter-spacing:.13em;font:600 13px Consolas,monospace}
h1{font-size:clamp(23px,2.1vw,32px);font-weight:550;margin:.16em 0 .45em}
a{color:#bbd7f0;text-underline-offset:4px}
nav a,aside a{font-size:14px;text-decoration:none}
a:hover{text-decoration:underline}
input{position:absolute;opacity:0}
label{display:inline-block;font-size:14px;padding:5px 13px;cursor:pointer;
  border-radius:20px;margin:2px 6px 2px 0;border:1px solid #3a4b60}
label.side{border-radius:7px;padding:5px 18px}
input:checked+label{background:var(--mint);border-color:var(--mint);color:#081d22;font-weight:600}
input:focus-visible+label,a:focus-visible{outline:2px solid #ffd08c;outline-offset:3px}
i{border-left:1px solid #45586b;height:22px;display:inline-block;margin:0 12px;vertical-align:middle}
section{display:none;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-top:12px}
aside{color:#b4cadf;grid-column:1/-1;font-size:14px}aside strong{color:#e0eaf4}
aside nav{margin-left:auto}
figure{min-width:0;margin:0;border:1px solid #324154;background:#172536;
  overflow:hidden;border-radius:10px}
h2{font-size:17px;font-weight:550;margin:8px 14px}
h2 small{color:#b4c6d9;font-size:13px;font-weight:400}
figure:first-of-type h2{color:var(--mint)}figure:last-child h2{color:#ffd096}
figure a,svg{display:block;width:100%}figure a+a{margin-top:5px}
figure a:hover,figure a:focus-visible{outline:2px solid var(--mint);outline-offset:-2px}
footer{padding-top:12px;color:#99aec4;font-size:13px}
@media(min-width:1000px) and (max-height:890px){
  body{padding-top:12px;max-width:clamp(1090px,142vh,1430px)}h1{font-size:24px;margin:3px 0 8px}
  h2{margin:5px 12px}section{gap:8px;margin-top:8px}footer{padding-top:6px}
}
@media(max-width:850px){i{display:block;height:4px}aside nav{margin-left:0}}
@media(max-width:620px){section{grid-template-columns:1fr}label{padding:5px 10px}}
"""


def sources(side, key):
    if key == "return":
        suffix = "_left" if side == "left" else ""
        return "ear_return" + suffix, "ear_silver_joint" + suffix
    stem = f"caps_{side}_" + key.removesuffix("_clay")
    end = "_clay" if key.endswith("_clay") else ""
    return stem + end, stem + "_silver" + end


def window(side, key):
    if key == "return":
        return (236 if side == "left" else 307, 390, 425, 415)
    if key.startswith("taper"):
        return (73, 255, 820, 650)
    return (123, 208, 720, 720)


def paired_views(shots):
    """The candidate half of two independent captures must be pixel-identical."""
    checks = []
    for side in SIDES:
        for key in VIEWS:
            a, b = sources(side, key)
            x, y, w, h = window(side, key)
            rect = np.s_[y : y + h, x : x + w, :3]
            with (
                Image.open(shots / (a + ".png")) as old,
                Image.open(shots / (b + ".png")) as silver,
            ):
                if old.size != (1900, 1080) or old.size != silver.size:
                    raise ValueError(f"Incorrect review resolution: {a}, {b}")
                p, q = np.asarray(old)[rect], np.asarray(silver)[rect]
                if not np.array_equal(p, q) or p.std() < 12:
                    raise ValueError(f"Missing or mismatched candidate pane: {a}, {b}")
            checks.append(
                {"side": side, "view": key, "sources": [a, b], "xywh": [x, y, w, h]}
            )
    return checks


def viewport(side, key, column):
    x, y, w, h = window(side, key)
    x += PANE if column else 0
    file = sources(side, key)[int(column == 2)]
    path = f"审核示例/{file}.png"
    label = f"{SIDES[side]} · {VIEWS[key][0]}"
    return f"""<a href="{path}" title="打开完整截图：{label}">
<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{label}" viewBox="{x} {y} {w} {h}">
<image width="1900" height="1080" href="{path}"/></svg></a>"""


def render():
    options, panels, rules = [], [], []
    notes = {
        "pair": (
            "两排对照",
            "上排白模，下排四边面。先看外缘的收束，再看耳轮和耳垂中间的转弯。",
        ),
        **VIEWS,
    }
    for group, items in (
        ("side", SIDES),
        ("view", {k: n[0] for k, n in notes.items()}),
    ):
        if group == "view":
            options.append("<i></i>")
        for idx, (key, caption) in enumerate(items.items()):
            checked = ' checked="checked"' if idx == 0 else ""
            options.append(
                f'<input type="radio" name="{group}" id="{key}"{checked}/>'
                f'<label for="{key}" class="{group}">{caption}</label>'
            )
    for side, ear in SIDES.items():
        for key, (title, note) in notes.items():
            rules.append(
                f"#{side}:checked~#{key}:checked~.{side}.{key}{{display:grid}}"
            )
            panels.append(f"""<section class="{side} {key}" aria-label="{ear} · {title}">
<aside><strong>{ear}</strong>{note}<nav>
<a href="审核示例/caps_{side}_taper_light_-61.png">侧光 A</a>
<a href="审核示例/caps_{side}_taper_light_61.png">侧光 B</a>
<a href="审核示例/caps_{side}_taper_npr.png">实际材质</a></nav></aside>""")
            for column, (name, tag) in enumerate(
                (("本轮", "bands153"), ("上一版", "bands151"), ("银狼", "本机静态参考"))
            ):
                panels.append(f"<figure><h2>{name}<small>{tag}</small></h2>")
                for camera in ("taper_clay", "taper") if key == "pair" else (key,):
                    panels.append(viewport(side, camera, column))
                panels.append("</figure>")
            panels.append("</section>")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file:"/>
<title>双耳下半部 · bands153 同机位对照</title><style>{STYLE}{"".join(rules)}</style></head>
<body><header><div><b>BEAVER / FACE REVIEW</b><h1>从耳轮到耳垂</h1></div>
<nav><a href="审核示例/overview.png">四视图</a><a href="审核示例/caps_support.png">改动范围</a></nav></header>
<main>{"".join(options)}{"".join(panels)}</main>
<footer><span>左右按正视画面区分。按脸高、鼻尖和中线对齐，没有单独缩放耳朵。</span>
<span>点图打开原始双窗截图。银狼布线为三角面推断配对。</span></footer></body></html>
"""


def check(page, shots):
    doc = ElementTree.fromstring(page.split("\n", 1)[1])
    assert [s.get("id") for s in doc.findall(".//input[@checked]")] == ["right", "pair"]
    assert len(doc.findall(".//section")) == len(SIDES) * (len(VIEWS) + 1)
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
    print("MATCHED_CAMERAS", len(pairs))
