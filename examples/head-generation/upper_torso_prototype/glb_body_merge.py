"""Reversible binary glTF Body-only merger: freezes Face (morphs!) and Hair bit-for-bit."""

from __future__ import annotations

import copy
import json
import struct
import sys
from pathlib import Path
from typing import Any

HAIR_PKG = Path(__file__).resolve().parent.parent / "procedural_hair"
if str(HAIR_PKG) not in sys.path:
    sys.path.insert(0, str(HAIR_PKG))
from glb_hair_merge import read_glb


def _pack_glb(doc: dict[str, Any], bin_b: bytes) -> bytes:
    j_b = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    j_b += b" " * (-len(j_b) % 4)
    bin_b += b"\x00" * (-len(bin_b) % 4)
    total = 12 + 8 + len(j_b) + 8 + len(bin_b)
    return (
        struct.pack("<III", 0x46546C67, 2, total)
        + struct.pack("<II", len(j_b), 0x4E4F534A)
        + j_b
        + struct.pack("<II", len(bin_b), 0x004E4942)
        + bin_b
    )


def merge_body(base_glb: bytes, new_body_glb: bytes) -> tuple[bytes, dict[str, Any]]:
    """Replace ONLY Body mesh in base_glb while preserving Face and Hair bit-for-bit."""
    base_doc, base_bin = read_glb(base_glb)
    src_doc, src_bin = read_glb(new_body_glb)

    out_doc = copy.deepcopy(base_doc)
    base_pad = -len(base_bin) % 4
    bin_off = len(base_bin) + base_pad
    out_bin = base_bin + b"\x00" * base_pad + src_bin

    bv_base = len(out_doc.get("bufferViews", []))
    acc_base = len(out_doc.get("accessors", []))
    for bv in src_doc.get("bufferViews", []):
        nbv = copy.deepcopy(bv)
        nbv["buffer"] = 0
        nbv["byteOffset"] = int(nbv.get("byteOffset", 0)) + bin_off
        out_doc.setdefault("bufferViews", []).append(nbv)
    for acc in src_doc.get("accessors", []):
        nacc = copy.deepcopy(acc)
        if "bufferView" in nacc:
            nacc["bufferView"] = int(nacc["bufferView"]) + bv_base
        if "sparse" in nacc:
            sp = nacc["sparse"]
            if "indices" in sp and "bufferView" in sp["indices"]:
                sp["indices"]["bufferView"] = int(sp["indices"]["bufferView"]) + bv_base
            if "values" in sp and "bufferView" in sp["values"]:
                sp["values"]["bufferView"] = int(sp["values"]["bufferView"]) + bv_base
        out_doc.setdefault("accessors", []).append(nacc)

    src_node = next(
        (n for n in src_doc["nodes"] if n.get("name") == "Body"),
        src_doc["nodes"][0],
    )
    src_mesh = copy.deepcopy(src_doc["meshes"][src_node["mesh"]])
    for prim in src_mesh["primitives"]:
        prim["attributes"] = {
            k: int(v) + acc_base for k, v in prim["attributes"].items()
        }
        if "indices" in prim:
            prim["indices"] = int(prim["indices"]) + acc_base
        if "targets" in prim:
            prim["targets"] = [
                {k: int(v) + acc_base for k, v in tgt.items()}
                for tgt in prim["targets"]
            ]
        prim.pop("material", None)

    body_node = next(n for n in out_doc["nodes"] if n.get("name") == "Body")
    body_mesh_idx = int(body_node["mesh"])
    if "weights" in src_mesh:
        body_node["weights"] = list(src_mesh["weights"])
    elif "weights" in src_node:
        body_node["weights"] = list(src_node["weights"])
    else:
        body_node.pop("weights", None)
    # Preserve original Body material slot if present
    orig_prims = out_doc["meshes"][body_mesh_idx].get("primitives", [])
    if orig_prims and "material" in orig_prims[0]:
        src_mesh["primitives"][0]["material"] = orig_prims[0]["material"]
    out_doc["meshes"][body_mesh_idx] = src_mesh
    out_doc["buffers"] = [{"byteLength": len(out_bin)}]

    merged = _pack_glb(out_doc, out_bin)
    # Bit-for-bit proof that Face and Hair meshes + original binary prefix are untouched!
    check_doc, check_bin = read_glb(merged)
    frozen_roles = {}
    for role in ("Face", "Hair"):
        bn = next(n for n in base_doc["nodes"] if n.get("name") == role)
        cn = next(n for n in check_doc["nodes"] if n.get("name") == role)
        frozen_roles[role] = (
            base_doc["meshes"][bn["mesh"]] == check_doc["meshes"][cn["mesh"]]
            and bn == cn
        )
    report = {
        "frozen_roles": frozen_roles,
        "original_binary_prefix_preserved": check_bin[: len(base_bin)] == base_bin,
        "body_attributes": sorted(src_mesh["primitives"][0]["attributes"].keys()),
    }
    return merged, report
