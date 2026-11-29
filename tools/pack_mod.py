#!/usr/bin/env python3
"""
pack_mod.py
Pack all 7 PC `.dat` text databases from `data/yomawari3_pc_thai.csv` (`TH_PUA`),
verify every patched field via round-trip readback, and optionally build/install
the complete mod into the target PC game directory (with automatic pre-edit backup).
"""

import argparse
from collections import defaultdict
import csv
from datetime import datetime
import os
import shutil
import struct
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)

TARGET_DATS = [
    "StringList.dat",
    "Item.dat",
    "Quest.dat",
    "QuestCategory.dat",
    "Memory.dat",
    "Trophy.dat",
    "KeyConfig.dat",
]


def read_str_at(data: bytes, ps: int, off: int) -> str:
    p = ps + off
    if p < ps or p >= len(data):
        return ""
    e = data.find(b"\x00", p)
    return data[p:e].decode("utf-8", errors="replace") if e != -1 else ""


def pack_databases(csv_path: str, clean_db_dir: str, out_db_dir: str):
    os.makedirs(out_db_dir, exist_ok=True)
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    by_file = defaultdict(list)
    for r in rows:
        by_file[r["File"]].append(r)

    total_patched = 0
    for fn in TARGET_DATS:
        src_path = os.path.join(clean_db_dir, fn)
        out_path = os.path.join(out_db_dir, fn)
        data = bytearray(open(src_path, "rb").read())
        rs, cnt, _ = struct.unpack_from("<3I", data, 0)
        ps = 12 + rs * cnt
        base_pool_len = len(data) - ps

        pool_append = bytearray(b"\x00")
        str_cache = {"": base_pool_len}

        def intern_str(s: str) -> int:
            if s in str_cache:
                return str_cache[s]
            off = base_pool_len + len(pool_append)
            pool_append.extend(s.encode("utf-8") + b"\x00")
            str_cache[s] = off
            return off

        file_rows = by_file[fn]
        patch_map = {
            (int(r["RecordIndex"]), int(r["FieldIndex"])): r["TH_PUA"]
            for r in file_rows
        }

        # Sync Item.dat NameAlt (f[13]) where it matched Name (f[4]) on original PC
        if fn == "Item.dat":
            synced = 0
            for ridx in range(cnt):
                if (ridx, 4) in patch_map and (ridx, 13) not in patch_map:
                    rec_off = 12 + ridx * rs
                    n4 = read_str_at(data, ps, struct.unpack_from("<I", data, rec_off + 4 * 4)[0])
                    n13 = read_str_at(data, ps, struct.unpack_from("<I", data, rec_off + 13 * 4)[0])
                    if n13.strip() and n13 == n4:
                        patch_map[(ridx, 13)] = patch_map[(ridx, 4)]
                        synced += 1
            print(f"  Item.dat: synced {synced} shared NameAlt slots")

        for (ridx, fidx), new_text in patch_map.items():
            assert 0 <= ridx < cnt, f"{fn}: invalid record {ridx}"
            struct.pack_into("<I", data, 12 + ridx * rs + fidx * 4, intern_str(new_text))

        with open(out_path, "wb") as f:
            f.write(data)
            f.write(pool_append)

        # Round-trip verify every single CSV row
        ver = open(out_path, "rb").read()
        v_rs, v_cnt, _ = struct.unpack_from("<3I", ver, 0)
        v_ps = 12 + v_rs * v_cnt
        for r in file_rows:
            ridx = int(r["RecordIndex"])
            fidx = int(r["FieldIndex"])
            v_off = struct.unpack_from("<I", ver, 12 + ridx * v_rs + fidx * 4)[0]
            actual = read_str_at(ver, v_ps, v_off)
            assert actual == r["TH_PUA"], f"Round-trip mismatch in {fn}[{ridx}:{fidx}]"

        total_patched += len(patch_map)
        print(f"Packed & verified {fn:18s}: {len(patch_map):4d} fields ({len(file_rows):4d} CSV rows)")

    print(f"All {len(TARGET_DATS)} .dat files verified ({total_patched:,} fields patched).")


def backup_game_files(game_dir: str, include_nltx: bool) -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak_dir = os.path.join(game_dir, f"bak_{ts}")
    os.makedirs(os.path.join(bak_dir, "Data", "Database"), exist_ok=True)
    for fn in TARGET_DATS:
        src = os.path.join(game_dir, "Data", "Database", fn)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(bak_dir, "Data", "Database", fn))
    if include_nltx:
        os.makedirs(os.path.join(bak_dir, "Data", "Texture"), exist_ok=True)
        nltx = os.path.join(game_dir, "Data", "Texture", "fontTexture.nltx")
        if os.path.isfile(nltx):
            shutil.copy2(nltx, os.path.join(bak_dir, "Data", "Texture", "fontTexture.nltx"))
    print(f"Created pre-edit backup -> {bak_dir}")
    return bak_dir


def main():
    ap = argparse.ArgumentParser(description="Pack Thai PC mod (.dat + optional fontTexture.nltx)")
    ap.add_argument("--csv", default=os.path.join(REPO_ROOT, "data", "yomawari3_pc_thai.csv"))
    ap.add_argument("--game-dir", required=True, help="Path to Yomawari Lost in the Dark PC folder")
    ap.add_argument("--clean-db", help="Optional path to clean Data/Database (defaults to <game-dir>/Data/Database)")
    ap.add_argument("--out-dir", default=os.path.join(REPO_ROOT, "build", "Data"))
    ap.add_argument("--install", action="store_true", help="Backup game files first, then install built files into --game-dir")
    args = ap.parse_args()

    clean_db = args.clean_db or os.path.join(args.game_dir, "Data", "Database")
    out_db = os.path.join(args.out_dir, "Database")
    pack_databases(args.csv, clean_db, out_db)

    if args.install:
        nltx_built = os.path.join(args.out_dir, "Texture", "fontTexture.nltx")
        has_nltx = os.path.isfile(nltx_built)
        backup_game_files(args.game_dir, include_nltx=has_nltx)
        for fn in TARGET_DATS:
            shutil.copy2(os.path.join(out_db, fn), os.path.join(args.game_dir, "Data", "Database", fn))
        if has_nltx:
            shutil.copy2(nltx_built, os.path.join(args.game_dir, "Data", "Texture", "fontTexture.nltx"))
        print(f"Installed mod into {args.game_dir}")


if __name__ == "__main__":
    main()
