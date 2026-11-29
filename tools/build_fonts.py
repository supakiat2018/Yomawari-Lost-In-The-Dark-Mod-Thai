#!/usr/bin/env python3
"""
build_fonts.py
Extract original `.ks4` fonts from `fontTexture.nltx`, merge Thai (`U+0E00-U+0E7F`)
and Thai PUA (`U+F000-U+F8FF`) glyphs from a donor TTF (`fonts/Lora-Medium.ttf`),
verify visual rendering, and repack `fontTexture.nltx`.
"""

import argparse
import json
import os
import sys

from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from PIL import Image, ImageDraw, ImageFont

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

from ks4_tool import pack_dsarc_fl, unpack_dsarc_fl, unwrap_ks4_font  # noqa: E402

TARGET_KS4 = [
    "fot-utrillopro-m.ks4",
    "armedlemon.ks4",
    "crayon_1-1.ks4",
]


def convert_cff_to_ttf(font: TTFont, max_err: float = 1.0):
    """Convert an OpenType CFF (`OTTO`) font into TrueType outlines (`glyf`/`loca`)."""
    glyph_order = font.getGlyphOrder()
    glyph_set = font.getGlyphSet()
    glyf = newTable("glyf")
    glyf.glyphs = {}
    for gname in glyph_order:
        tt_pen = TTGlyphPen(None)
        cu2qu_pen = Cu2QuPen(tt_pen, max_err=max_err, reverse_direction=True)
        glyph_set[gname].draw(cu2qu_pen)
        glyf.glyphs[gname] = tt_pen.glyph()

    for tag in ("CFF ", "CFF2", "VORG"):
        if tag in font:
            del font[tag]

    font.sfntVersion = "\x00\x01\x00\x00"
    font["glyf"] = glyf
    font["loca"] = newTable("loca")
    maxp = font["maxp"]
    maxp.tableVersion = 0x00010000
    maxp.maxZones = 1
    maxp.maxTwilightPoints = 0
    maxp.maxStorage = 0
    maxp.maxFunctionDefs = 0
    maxp.maxInstructionDefs = 0
    maxp.maxStackElements = 0
    maxp.maxSizeOfInstructions = 0
    maxp.maxComponentElements = 0
    maxp.maxComponentDepth = 0
    font["head"].indexToLocFormat = 1
    if "post" in font:
        font["post"].formatType = 3.0


def merge_thai_pua(orig_font_path: str, thai_ttf_path: str, out_ttf_path: str):
    """Merge Thai + PUA glyphs into a game font (handles both CFF OTF and TrueType TTF)."""
    base = TTFont(orig_font_path)
    # Must read vertical metrics BEFORE mutating maxp.numGlyphs
    base_vmtx = base["vmtx"] if "vmtx" in base else None

    if base.sfntVersion == "OTTO":
        print(f"Converting CFF -> TrueType: {os.path.basename(orig_font_path)}")
        convert_cff_to_ttf(base)

    thai = TTFont(thai_ttf_path)
    base_upem = base["head"].unitsPerEm
    thai_upem = thai["head"].unitsPerEm
    scale = base_upem / thai_upem

    thai_cmap = thai.getBestCmap()
    thai_gset = thai.getGlyphSet()
    thai_hmtx = thai["hmtx"]
    base_glyf = base["glyf"]
    base_hmtx = base["hmtx"]

    target_cps = sorted(
        cp for cp in thai_cmap if (0x0E00 <= cp <= 0x0E7F) or (0xF000 <= cp <= 0xF8FF)
    )

    glyph_order = list(base.getGlyphOrder())
    existing = set(glyph_order)
    name_map = {}

    for cp in target_cps:
        old_gn = thai_cmap[cp]
        if old_gn in name_map:
            continue
        new_gn = f"thai_{old_gn}"
        while new_gn in existing:
            new_gn = "_" + new_gn
        existing.add(new_gn)
        name_map[old_gn] = new_gn
        glyph_order.append(new_gn)

    base.setGlyphOrder(glyph_order)

    for old_gn, new_gn in name_map.items():
        tt_pen = TTGlyphPen(None)
        draw_pen = tt_pen if abs(scale - 1.0) < 1e-6 else TransformPen(tt_pen, (scale, 0, 0, scale, 0, 0))
        thai_gset[old_gn].draw(draw_pen)
        g = tt_pen.glyph()
        if hasattr(g, "coordinates") and len(g.coordinates) > 0 and hasattr(g.coordinates, "toInt"):
            g.coordinates.toInt()
        base_glyf[new_gn] = g

        adv, lsb = thai_hmtx[old_gn]
        base_hmtx[new_gn] = (int(round(adv * scale)), int(round(lsb * scale)))

    for table in base["cmap"].tables:
        if table.isUnicode():
            for cp in target_cps:
                table.cmap[cp] = name_map[thai_cmap[cp]]

    base["maxp"].numGlyphs = len(glyph_order)
    base["hhea"].numberOfHMetrics = len(glyph_order)
    if base_vmtx is not None:
        for new_gn in name_map.values():
            base_vmtx.metrics[new_gn] = (base_upem, base["hhea"].ascent)
        if "vhea" in base:
            base["vhea"].numberOfVMetrics = len(glyph_order)

    os.makedirs(os.path.dirname(os.path.abspath(out_ttf_path)), exist_ok=True)
    base.save(out_ttf_path)
    print(f"Built {out_ttf_path} ({os.path.getsize(out_ttf_path):,} B, +{len(name_map)} glyphs, scale={scale:.4f})")


def convert_with_mapping(text: str, mapping: dict) -> str:
    max_len = max(len(k) for k in mapping) if mapping else 1
    out = []
    i = 0
    n = len(text)
    while i < n:
        matched = False
        for L in range(min(max_len, n - i), 0, -1):
            sub = text[i : i + L]
            if sub in mapping:
                out.append(mapping[sub])
                i += L
                matched = True
                break
        if not matched:
            out.append(text[i])
            i += 1
    return "".join(out)


def render_preview(font_pairs: list, mapping_path: str, out_png: str):
    with open(mapping_path, encoding="utf-8-sig") as f:
        mapping = json.load(f)
    sample = "โยมาวาริ: หลงทางในความมืด — ที่นี่ ปู่ น้ำ ฟื้น ปั้น ญู ฎุ กด ⓐ"
    pua = convert_with_mapping(sample, mapping)
    img = Image.new("RGB", (1150, 90 * len(font_pairs) + 30), (16, 16, 20))
    draw = ImageDraw.Draw(img)
    y = 20
    for label, fp in font_pairs:
        fnt = ImageFont.truetype(fp, 30)
        draw.text((20, y), f"[{label}]", fill=(180, 220, 255))
        draw.text((20, y + 26), pua, font=fnt, fill=(255, 255, 255))
        y += 90
    img.save(out_png)
    print(f"Saved font preview -> {out_png}")


def main():
    ap = argparse.ArgumentParser(description="Build Thai+PUA fonts and pack fontTexture.nltx")
    ap.add_argument("--nltx", required=True, help="Path to clean original Data/Texture/fontTexture.nltx")
    ap.add_argument("--thai-font", default=os.path.join(REPO_ROOT, "fonts", "Lora-Medium.ttf"))
    ap.add_argument("--mapping", default=os.path.join(REPO_ROOT, "data", "Mapping.json"))
    ap.add_argument("--work-dir", default=os.path.join(REPO_ROOT, "build", "fonts"))
    ap.add_argument("--out-nltx", default=os.path.join(REPO_ROOT, "build", "Data", "Texture", "fontTexture.nltx"))
    args = ap.parse_args()

    orig_dir = os.path.join(args.work_dir, "ks4_orig")
    unpack_dsarc_fl(args.nltx, orig_dir)

    replace_map = {}
    preview_pairs = []
    for ks4_name in TARGET_KS4:
        base_stem = os.path.splitext(ks4_name)[0]
        raw_font = unwrap_ks4_font(open(os.path.join(orig_dir, ks4_name), "rb").read())
        ext = ".otf" if raw_font[:4] == b"OTTO" else ".ttf"
        real_path = os.path.join(orig_dir, f"{base_stem}_real{ext}")
        with open(real_path, "wb") as f:
            f.write(raw_font)

        thai_out = os.path.join(args.work_dir, f"{base_stem}_thai.ttf")
        merge_thai_pua(real_path, args.thai_font, thai_out)
        replace_map[ks4_name] = thai_out
        preview_pairs.append((base_stem, thai_out))

    render_preview(preview_pairs, args.mapping, os.path.join(args.work_dir, "fonts_verify.png"))
    pack_dsarc_fl(args.nltx, replace_map, args.out_nltx)


if __name__ == "__main__":
    main()
