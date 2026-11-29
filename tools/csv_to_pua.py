#!/usr/bin/env python3
"""
csv_to_pua.py
Convert `TH_Standard` into `TH_PUA` inside `data/yomawari3_pc_thai.csv`
using Longest-Match-First against `data/Mapping.json`.
"""

import argparse
import csv
import json
import os

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)

COMBINING_MARKS = set(
    "\u0e31\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e3a"
    "\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4d\u0e4e"
)


def load_mapping(path: str) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    return {str(k): str(v) for k, v in data.items() if k and v}


def convert_text_to_pua(text: str, mapping: dict, max_len: int) -> str:
    if not text:
        return text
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


def main():
    ap = argparse.ArgumentParser(description="Update TH_PUA column from TH_Standard in CSV")
    ap.add_argument("--csv", default=os.path.join(REPO_ROOT, "data", "yomawari3_pc_thai.csv"))
    ap.add_argument("--mapping", default=os.path.join(REPO_ROOT, "data", "Mapping.json"))
    ap.add_argument("--check-only", action="store_true", help="Verify without writing file")
    args = ap.parse_args()

    mapping = load_mapping(args.mapping)
    max_len = max(len(k) for k in mapping)

    with open(args.csv, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
        fieldnames = list(rows[0].keys())

    if "TH_PUA" not in fieldnames:
        idx = fieldnames.index("TH_Standard") + 1
        fieldnames.insert(idx, "TH_PUA")

    rem_marks = 0
    for r in rows:
        pua = convert_text_to_pua(r["TH_Standard"], mapping, max_len) if r["TH_Standard"] else ""
        if not args.check_only:
            r["TH_PUA"] = pua
        elif r.get("TH_PUA", "") != pua:
            raise AssertionError(f"TH_PUA out of sync on {r['File']}:{r['RecordIndex']}:{r['Field']}")
        rem_marks += sum(1 for c in pua if c in COMBINING_MARKS)

    assert rem_marks == 0, f"Found {rem_marks} unmapped combining Thai marks!"

    if not args.check_only:
        with open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(rows)
        print(f"Updated TH_PUA in {args.csv} ({len(rows):,} rows, 0 unmapped marks).")
    else:
        print(f"Verified TH_PUA in {args.csv} ({len(rows):,} rows, 0 diffs, 0 unmapped marks).")


if __name__ == "__main__":
    main()
