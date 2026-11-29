#!/usr/bin/env python3
"""
ks4_tool.py
Extract and repack `DSARC FL` archives (`fontTexture.nltx`) and decode/encode
`YKCMP_V1` compressed `.ks4` font streams (Type 3 Huffman and Type 4 LZSS).
"""

import argparse
import os
import struct


class HuffNode:
    __slots__ = ("val", "left", "right", "weight")

    def __init__(self, val=-1, weight=0, left=None, right=None):
        self.val = val
        self.weight = weight
        self.left = left
        self.right = right


def _build_huffman_tree(freqs):
    nodes = [HuffNode(val=i, weight=w) for i, w in enumerate(freqs) if w > 0]
    while len(nodes) > 1:
        min1_idx, min1_w = 0, 0xFFFFFFFF
        for idx, n in enumerate(nodes):
            if n.weight < min1_w:
                min1_w, min1_idx = n.weight, idx
        min2_idx, min2_w = 0, 0xFFFFFFFF
        for idx, n in enumerate(nodes):
            if idx != min1_idx and n.weight < min2_w:
                min2_w, min2_idx = n.weight, idx
        n1, n2 = nodes[min1_idx], nodes[min2_idx]
        parent = HuffNode(val=-1, weight=n1.weight + n2.weight, left=n2, right=n1)
        lo, hi = (min1_idx, min2_idx) if min1_idx < min2_idx else (min2_idx, min1_idx)
        nodes[lo] = parent
        nodes.pop(hi)
    return nodes[0]


def decompress_ykcmp_type3(data: bytes) -> bytes:
    """Decompress YKCMP_V1 type 3 (canonical-style Huffman bitstream)."""
    assert data[:8] == b"YKCMP_V1", f"Bad magic: {data[:8]!r}"
    ptype, total_bits, uncomp_sz = struct.unpack_from("<III", data, 8)
    assert ptype == 3, f"Expected YKCMP type 3, got {ptype}"
    freqs = struct.unpack_from("<256I", data, 20)
    root = _build_huffman_tree(freqs)
    num_bits = total_bits - 0x20A0
    bitstream = data[0x414:]
    out = bytearray()
    node = root
    for bit_idx in range(num_bits):
        b = bitstream[bit_idx >> 3]
        bit = (b >> (7 - (bit_idx & 7))) & 1
        node = node.right if bit else node.left
        if node.left is None and node.right is None:
            out.append(node.val)
            node = root
            if len(out) >= uncomp_sz:
                break
    return bytes(out)


def decompress_ykcmp_type4(data: bytes) -> bytes:
    """Decompress YKCMP_V1 type 4 (byte-aligned LZSS variant)."""
    assert data[:8] == b"YKCMP_V1", f"Bad magic: {data[:8]!r}"
    ptype, comp_sz, uncomp_sz = struct.unpack_from("<III", data, 8)
    assert ptype == 4, f"Expected YKCMP type 4, got {ptype}"
    i = 20
    out = bytearray()
    while i < comp_sz and len(out) < uncomp_sz:
        tag = data[i]
        i += 1
        if tag < 0x80:
            out.extend(data[i : i + tag])
            i += tag
        elif tag < 0xC0:
            ln = ((tag >> 4) & 0x03) + 1
            dist = (tag & 0x0F) + 1
            for _ in range(ln):
                out.append(out[-dist])
        elif tag < 0xE0:
            ln = (tag - 0xC0) + 2
            dist = data[i] + 1
            i += 1
            for _ in range(ln):
                out.append(out[-dist])
        else:
            b2, b3 = data[i], data[i + 1]
            i += 2
            ln = ((tag & 0x1F) << 4) + (b2 >> 4) + 3
            dist = ((b2 & 0x0F) << 8) + b3 + 1
            for _ in range(ln):
                out.append(out[-dist])
    return bytes(out)


def unwrap_ks4_font(raw_ks4: bytes) -> bytes:
    """Iteratively unwrap nested YKCMP_V1 layers until raw OTF/TTF bytes remain."""
    cur = raw_ks4
    while cur[:8] == b"YKCMP_V1":
        ptype = struct.unpack_from("<I", cur, 8)[0]
        if ptype == 3:
            cur = decompress_ykcmp_type3(cur)
        elif ptype == 4:
            cur = decompress_ykcmp_type4(cur)
        else:
            raise ValueError(f"Unsupported YKCMP_V1 type: {ptype}")
    return cur


def compress_ykcmp_type4_store(raw_bytes: bytes) -> bytes:
    """Wrap raw TTF/OTF bytes as a valid YKCMP_V1 type 4 stream (literal chunks)."""
    payload = bytearray()
    n = len(raw_bytes)
    i = 0
    while i < n:
        chunk_len = min(0x7F, n - i)
        payload.append(chunk_len)
        payload.extend(raw_bytes[i : i + chunk_len])
        i += chunk_len
    comp_sz = 20 + len(payload)
    header = struct.pack("<8sIII", b"YKCMP_V1", 4, comp_sz, n)
    return header + bytes(payload)


def unpack_dsarc_fl(nltx_path: str, out_dir: str):
    """Extract all entries from a DSARC FL archive (`fontTexture.nltx`)."""
    os.makedirs(out_dir, exist_ok=True)
    with open(nltx_path, "rb") as f:
        data = f.read()
    assert data[:8] == b"DSARC FL", f"Bad DSARC FL magic in {nltx_path}"
    count, _ = struct.unpack_from("<II", data, 8)
    entries = []
    for i in range(count):
        rec = data[16 + i * 128 : 16 + (i + 1) * 128]
        name = rec[:112].split(b"\x00", 1)[0].decode("latin1")
        _, sz, off, _ = struct.unpack_from("<4I", rec, 112)
        entries.append((name, sz, off))
        with open(os.path.join(out_dir, name), "wb") as out_f:
            out_f.write(data[off : off + sz])
    return entries


def pack_dsarc_fl(orig_nltx: str, replace_map: dict, out_nltx: str):
    """Repack `fontTexture.nltx`, replacing target `.ks4` entries with raw TTF files wrapped in YKCMP type 4."""
    with open(orig_nltx, "rb") as f:
        orig_data = f.read()
    assert orig_data[:8] == b"DSARC FL"
    count, unk = struct.unpack_from("<II", orig_data, 8)

    items = []
    for i in range(count):
        rec = orig_data[16 + i * 128 : 16 + (i + 1) * 128]
        name = rec[:112].split(b"\x00", 1)[0].decode("latin1")
        _, sz, off, _ = struct.unpack_from("<4I", rec, 112)
        if name in replace_map:
            with open(replace_map[name], "rb") as rf:
                raw_font = rf.read()
            payload = compress_ykcmp_type4_store(raw_font)
            print(f"Replacing {name}: {sz:,} -> {len(payload):,} B (YKCMP type 4, raw={len(raw_font):,} B)")
        else:
            payload = orig_data[off : off + sz]
        items.append((name, payload))

    header_sz = 16 + count * 128
    cur_off = (header_sz + 2047) & ~2047
    table = bytearray(header_sz)
    struct.pack_into("<8sII", table, 0, b"DSARC FL", count, unk)

    chunks = [bytes(cur_off - header_sz)]
    for i, (name, payload) in enumerate(items):
        name_b = name.encode("latin1")
        assert len(name_b) < 112
        struct.pack_into("<112sIIQ", table, 16 + i * 128, name_b, 0, len(payload), cur_off)
        chunks.append(payload)
        end = cur_off + len(payload)
        next_off = (end + 2047) & ~2047
        if next_off > end:
            chunks.append(b"\x00" * (next_off - end))
        cur_off = next_off

    os.makedirs(os.path.dirname(os.path.abspath(out_nltx)), exist_ok=True)
    with open(out_nltx, "wb") as f:
        f.write(table)
        for c in chunks:
            f.write(c)
    print(f"Packed {out_nltx} ({os.path.getsize(out_nltx):,} bytes)")


def main():
    ap = argparse.ArgumentParser(description="Extract DSARC FL fontTexture.nltx and unwrap .ks4 fonts")
    ap.add_argument("--nltx", required=True, help="Path to original Data/Texture/fontTexture.nltx")
    ap.add_argument("--out-dir", default="build/ks4_orig", help="Output directory for extracted fonts")
    ap.add_argument(
        "--decode",
        nargs="*",
        default=["fot-utrillopro-m.ks4", "armedlemon.ks4", "crayon_1-1.ks4"],
        help=".ks4 entries to unwrap into raw TTF/OTF",
    )
    args = ap.parse_args()

    entries = unpack_dsarc_fl(args.nltx, args.out_dir)
    print(f"Unpacked {len(entries)} entries -> {args.out_dir}")
    for name in args.decode:
        ks4_path = os.path.join(args.out_dir, name)
        with open(ks4_path, "rb") as f:
            raw_font = unwrap_ks4_font(f.read())
        ext = ".otf" if raw_font[:4] == b"OTTO" else ".ttf"
        out_path = os.path.join(args.out_dir, os.path.splitext(name)[0] + "_real" + ext)
        with open(out_path, "wb") as f:
            f.write(raw_font)
        print(f"  Decoded {name} -> {out_path} ({len(raw_font):,} B, magic={raw_font[:4]!r})")


if __name__ == "__main__":
    main()
