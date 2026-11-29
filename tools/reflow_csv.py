#!/usr/bin/env python3
"""
reflow_csv.py
Rebalance overflowing `Item.dat` (`Desc1..Desc5`, visual width > 38) and
`Quest.dat` (`Desc1..Desc5`, visual width > 34) paragraphs across available
slots using `pythainlp` word segmentation and DP balanced wrapping.
"""

import argparse
import collections
import csv
import json
import os
import re
from pythainlp.tokenize import word_tokenize

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)

LIMITS = {"Item.dat": 38, "Quest.dat": 34}
COMFORT_CAPS = {"Item.dat": 33, "Quest.dat": 30}

TAG_RE = re.compile(r"<[^>]+>")
THAI_MARKS = set(
    "\u0e30\u0e31\u0e32\u0e33\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e3a"
    "\u0e45\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4d\u0e4e"
)
NO_LEAD_PUNCT = set("ๆฯ.,?!:;)'”’%")


def visual_width(s: str, valid_clusters: set) -> int:
    s = TAG_RE.sub("", s)
    w = j = 0
    while j < len(s):
        if "\u0E00" <= s[j] <= "\u0E7F":
            for L in (4, 3, 2):
                if j + L <= len(s) and s[j : j + L] in valid_clusters:
                    j += L
                    w += 1
                    break
            else:
                j += 1
                w += 1
        else:
            j += 1
            w += 1
    return w


def smart_join(lines: list) -> str:
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if not out:
            out = ln
        elif out.endswith(("(", "“")) or ln.startswith((")", "...", ",", ".", "?", "!")):
            out += ln
        elif ln.startswith('"') and out.count('"') % 2 == 0:
            out += " " + ln
        elif ln.startswith('"'):
            out += ln
        else:
            out += " " + ln
    return out


def tokenize_for_wrap(text: str) -> list:
    parts = re.split(r'(<[^>]+>|\s+|")', text)
    raw_tokens = []
    quote_open = False
    for p in parts:
        if not p:
            continue
        if p == '"':
            raw_tokens.append("<Q_OPEN>" if not quote_open else "<Q_CLOSE>")
            quote_open = not quote_open
        elif p.startswith("<") and p.endswith(">"):
            raw_tokens.append(p)
        elif p.isspace():
            if raw_tokens and raw_tokens[-1] != " ":
                raw_tokens.append(" ")
        else:
            raw_tokens.extend(word_tokenize(p, engine="newmm", keep_whitespace=False))

    merged = []
    for tok in raw_tokens:
        if tok == " ":
            merged.append(" ")
            continue
        if tok == "<Q_CLOSE>":
            if merged and merged[-1] == " ":
                merged.pop()
            merged[-1] = merged[-1] + '"' if merged else '"'
            continue
        if tok == "<Q_OPEN>":
            merged.append("<Q_OPEN>")
            continue
        is_comb = all(c in THAI_MARKS for c in tok)
        if merged and (is_comb or tok[0] in NO_LEAD_PUNCT or tok.startswith("...")):
            if merged[-1] == " ":
                merged.pop()
            if merged and merged[-1] != "<Q_OPEN>":
                merged[-1] += tok
                continue
        merged.append(tok)

    units = []
    pending_space = False
    pending_prefix = ""
    break_before_next = False
    for tok in merged:
        if tok == " ":
            pending_space = True
            continue
        if tok in ("<Q_OPEN>", "(", "“"):
            pending_prefix += '"' if tok == "<Q_OPEN>" else tok
            break_before_next = True
            continue
        units.append((pending_prefix + tok, pending_space and len(units) > 0, break_before_next))
        pending_prefix = ""
        pending_space = False
        break_before_next = False
    if pending_prefix and units:
        u, sp, br = units[-1]
        units[-1] = (u + pending_prefix, sp, br)
    return units


def dp_wrap(units: list, max_slots: int, limit: int, comfort_cap: int, valid_clusters: set):
    n = len(units)
    if n == 0:
        return [""] * max_slots
    seg_str = [[""] * (n + 1) for _ in range(n)]
    seg_w = [[0] * (n + 1) for _ in range(n)]
    for i in range(n):
        s = units[i][0]
        seg_str[i][i + 1] = s
        seg_w[i][i + 1] = visual_width(s, valid_clusters)
        for j in range(i + 2, n + 1):
            s = s + (" " if units[j - 1][1] else "") + units[j - 1][0]
            seg_str[i][j] = s
            seg_w[i][j] = visual_width(s, valid_clusters)

    total_w = seg_w[0][n]
    solutions = {}
    for k in range(1, max_slots + 1):
        target = total_w / k
        INF = 10**15
        dp = [[(INF, -1)] * (n + 1) for _ in range(k + 1)]
        dp[0][0] = (0.0, -1)
        for s_idx in range(1, k + 1):
            for end in range(1, n + 1):
                for start in range(end):
                    prev_cost = dp[s_idx - 1][start][0]
                    if prev_cost >= INF:
                        continue
                    w = seg_w[start][end]
                    if w > limit:
                        continue
                    pen = (w - target) ** 2
                    line_str = seg_str[start][end]
                    if end < n:
                        if units[end][1]:
                            pen -= 5.0
                        if units[end][2]:
                            pen -= 12.0
                        if line_str.endswith(("?", "!", "...", "ฯ", '"')):
                            pen -= 8.0
                    cand = prev_cost + pen
                    if cand < dp[s_idx][end][0]:
                        dp[s_idx][end] = (cand, start)
        if dp[k][n][0] < INF:
            res, cur = [], n
            for s_idx in range(k, 0, -1):
                prev = dp[s_idx][cur][1]
                res.append(seg_str[prev][cur])
                cur = prev
            res.reverse()
            solutions[k] = res

    if not solutions:
        return None

    chosen_k = None
    for k in sorted(solutions):
        lines = solutions[k]
        if max(visual_width(x, valid_clusters) for x in lines) <= comfort_cap and min(visual_width(x, valid_clusters) for x in lines) >= 14:
            chosen_k = k
    if chosen_k is None:
        for k in sorted(solutions):
            if max(visual_width(x, valid_clusters) for x in solutions[k]) <= comfort_cap:
                chosen_k = k
                break
        if chosen_k is None:
            chosen_k = min(solutions)

    out = solutions[chosen_k]
    while len(out) < max_slots:
        out.append("")
    return out


def main():
    ap = argparse.ArgumentParser(description="Reflow overflowing Item/Quest descriptions in CSV")
    ap.add_argument("--csv", default=os.path.join(REPO_ROOT, "data", "yomawari3_pc_thai.csv"))
    ap.add_argument("--mapping", default=os.path.join(REPO_ROOT, "data", "Mapping.json"))
    args = ap.parse_args()

    with open(args.mapping, encoding="utf-8-sig") as f:
        valid_clusters = set(json.load(f).keys())

    with open(args.csv, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
        fieldnames = list(rows[0].keys())

    groups = collections.defaultdict(list)
    for r in rows:
        if r["File"] in LIMITS and r["Field"].startswith("Desc"):
            groups[(r["File"], int(r["RecordIndex"]))].append(r)

    reflowed = 0
    for (fn, ridx), items in sorted(groups.items()):
        limit = LIMITS[fn]
        if max(visual_width(x["TH_Standard"], valid_clusters) for x in items) <= limit:
            continue
        merged = smart_join([x["TH_Standard"] for x in items])
        wrapped = dp_wrap(tokenize_for_wrap(merged), len(items), limit, COMFORT_CAPS[fn], valid_clusters)
        assert wrapped is not None, f"Failed to wrap {fn}[{ridx}]"
        assert re.sub(r"\s+", "", merged) == re.sub(r"\s+", "", "".join(wrapped))
        for item, new_ln in zip(items, wrapped):
            item["TH_Standard"] = new_ln
        reflowed += 1

    with open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    print(f"Reflowed {reflowed} records cleanly. (Run csv_to_pua.py afterwards to refresh TH_PUA.)")


if __name__ == "__main__":
    main()
