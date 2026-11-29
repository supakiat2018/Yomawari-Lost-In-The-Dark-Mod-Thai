# AGENTS.md — Technical Architecture & Modding Guide for AI Agents

This document captures the exact binary formats, font pipeline, Thai PUA mapping rules, and database layout of **Yomawari: Lost in the Dark (PC)** so any AI agent or developer can inspect, customize fonts, edit translations, and rebuild the mod cleanly without reverse-engineering from scratch.

---

## 1. Repository Layout

- `data/yomawari3_pc_thai.csv` — Master translation table (`5,755` rows, UTF-8 with BOM `utf-8-sig`).
  - Columns: `File, RecordIndex, NumericID, StringID, Field, FieldIndex, JP, EN_PC, TH_Standard, TH_PUA, Status`
- `data/Mapping.json` — `2,208` Thai syllable/cluster → PUA (`U+F000–U+F89F`) mappings (`max_len = 3`).
- `fonts/Lora-Medium.ttf` — SIL OFL TrueType donor font (`UPEM = 1000`, `9,251` glyphs) already containing Thai BMP (`U+0E00–U+0E7F`) + matching PUA glyphs (`U+F000–U+F8FF`).
- `tools/` — Portable Python 3 CLI scripts (`ks4_tool.py`, `build_fonts.py`, `reflow_csv.py`, `csv_to_pua.py`, `pack_mod.py`).

**Never commit copyrighted game assets or files > 100 MB** (`*.nltx` is ~93–103 MB, `*.dat`, `*.ks4`, `*.exe`, `*_real.*`).

---

## 2. Font Pipeline (`Data/Texture/fontTexture.nltx`)

### 2.1 `DSARC FL` Container (`fontTexture.nltx`)
- **Header (16 bytes):** `b"DSARC FL"` (`8B`) + `count` (`uint32 LE`) + `unk` (`uint32 LE`). Contains `20` font entries.
- **Entry Table (`count * 128` bytes starting at `0x10`):**
  - `name` (`112B` null-padded ASCII/Latin-1, e.g. `fot-utrillopro-m.ks4`)
  - `unk0` (`uint32 LE`) = `0`
  - `size` (`uint32 LE`)
  - `offset` (`uint64 LE` — 2048-byte aligned payload offset)

### 2.2 `YKCMP_V1` Compression Inside `.ks4`
Original `.ks4` entries are double-compressed:
1. **Outer layer (`YKCMP_V1`, `type = 3`, Huffman):**
   - Header: `b"YKCMP_V1"` (`8B`), `type=3` (`uint32`), `total_bits` (`uint32`), `uncomp_size` (`uint32`).
   - `256 * uint32` frequency table at offset `20` (`0x14`..`0x414`).
   - Huffman tree built sequentially selecting lowest weights (`left=n2`, `right=n1`), `num_bits = total_bits - 0x20A0`, bitstream at `0x414`.
2. **Inner layer (`YKCMP_V1`, `type = 4`, LZSS):**
   - Header: `b"YKCMP_V1"` (`8B`), `type=4` (`uint32`), `comp_size` (`uint32`), `uncomp_size` (`uint32`).
   - Stream at offset `20`:
     - `tag < 0x80`: literal run of `tag` bytes.
     - `0x80 <= tag < 0xC0`: 1-byte backref, `len = ((tag >> 4) & 3) + 1`, `dist = (tag & 0x0F) + 1`.
     - `0xC0 <= tag < 0xE0`: 2-byte backref, `len = (tag - 0xC0) + 2`, `dist = b2 + 1`.
     - `tag >= 0xE0`: 3-byte backref, `len = ((tag & 0x1F) << 4) + (b2 >> 4) + 3`, `dist = ((b2 & 0x0F) << 8) + b3 + 1`.
- **Repacking:** When packing modified TTFs back into `fontTexture.nltx`, a single valid `YKCMP_V1` `type = 4` literal-store wrapper (`compress_ykcmp_type4_store` in `tools/ks4_tool.py`) works directly in-game.

### 2.3 Target Fonts & Critical Merging Rules
The game uses **3 Japanese/UI fonts** that must all receive Thai + PUA glyphs:
1. `fot-utrillopro-m.ks4` *(Primary UI & Dialogue font)*:
   - Original unwrapped binary is **CFF OpenType (`OTTO`), `unitsPerEm = 1000`**.
   - **Rule:** Convert CFF (`CFF `) → TrueType (`glyf`/`loca`) using `Cu2QuPen` (`reverse_direction=True`) before copying TrueType Thai glyphs.
2. `armedlemon.ks4` *(Horror / stylized text)* & `crayon_1-1.ks4` *(Diary / crayon handwriting)*:
   - Original unwrapped binaries are **TrueType (`\x00\x01\x00\x00`), `unitsPerEm = 1024`** (`asc=880, desc=-144`).
   - **Critical Pitfall #1 (`vmtx` lazy loading):** Read `base["vmtx"]` *before* mutating `maxp.numGlyphs` or calling `setGlyphOrder`, otherwise `fontTools` throws `TTLibError: not enough 'vmtx' table data`.
   - **Critical Pitfall #2 (`UPEM` scaling):** Scale coordinates, `advanceWidth`, and `lsb` by `base_upem / thai_upem` (`1.024` for `1024 / 1000`).
- **How to swap in a different Thai font:**
  - Any replacement donor font MUST map both standard Thai BMP (`U+0E00–U+0E7F`) **and** all `2,208` precomposed cluster codepoints defined in `data/Mapping.json` (`U+F000–U+F89F`), OR regenerate a matching `Mapping.json` + PUA font pair and re-run `tools/csv_to_pua.py`.
  - Keep all existing base codepoints intact (especially button icon glyphs `ⓐ–ⓩ` / `ⓘ–ⓩ` in the original fonts!).

---

## 3. Thai PUA & Line-Wrapping Rules

### 3.1 Why PUA (`data/Mapping.json`)?
The PC engine renders text glyph-by-glyph without OpenType GPOS/GSUB Thai shaping. Without PUA precomposition, above/below vowels and tone marks (`ั`, `ิ`, `ี`, `ึ`, `ื`, `ุ`, `ู`, `่`, `้`, `๊`, `๋`, `์`, `็`, `ํ`) float/collide.
- Encode `TH_Standard` → `TH_PUA` using **Longest Match First** (`max_len = 3`) over `data/Mapping.json` (`tools/csv_to_pua.py`).
- Verify `0` unmapped combining marks remain (`\u0e31`, `\u0e34–\u0e3a`, `\u0e47–\u0e4e`).

### 3.2 Visual Width & `reflow_csv.py`
- Because PUA merges vowel/tone clusters into single glyphs, visual width is measured in **PUA cluster units** (`visual_width()`), *not* raw `len()`.
- Multi-line box safety ceilings derived from original `EN_PC` max widths:
  - `Item.dat` (`Desc1–Desc5`): max **`38`** clusters (`EN max = 45`)
  - `Quest.dat` (`Desc1–Desc5`): max **`34`** clusters (`EN max = 39`)
- `tools/reflow_csv.py` uses `pythainlp` (`newmm`) + balanced DP wrapping while protecting `<...>` tags and `"..."` quote parity.

---

## 4. `.dat` Database Binary Format & Packing Rules (`tools/pack_mod.py`)

### 4.1 `.dat` Binary Structure
All 7 translatable databases in `Data/Database/` share the same little-endian layout:
- **Header (12 bytes):** `record_size` (`uint32`), `record_count` (`uint32`), `unk` (`uint32`).
- **Records (`record_count * record_size` bytes):** array of `uint32` fields per record. String fields hold byte offsets **relative to `pool_start = 12 + record_size * record_count`**.
- **String Pool:** null-terminated UTF-8 strings (`b"\x00"`).

### 4.2 Files & Field Indices (`EN_PC` Target Slots)

| File | Total Records | Exported Rows | Key Field Indices (`EN` Slots Patched) |
|---|---:|---:|---|
| `StringList.dat` | 4,710 | 3,502 | `3` (`Text`; `0`=NumericID, `1`=StringID, `2`=JP) |
| `Item.dat` | 492 | 1,394 | `4` (`Name`), `13` (`NameAlt`), `27..31` (`Desc1..Desc5`) |
| `Quest.dat` | 118 | 705 | `3` (`Title`), `19..23` (`Desc1..Desc5`) |
| `QuestCategory.dat` | 17 | 49 | `5..7` (`Line1..Line3`) |
| `Memory.dat` | 15 | 34 | `3` (`Title`), `9..10` (`Desc1..Desc2`), `18` (`Subtitle`) |
| `Trophy.dat` | 25 | 50 | `3` (`Title`), `10` (`Desc`) |
| `KeyConfig.dat` | 13 | 21 | `6..8` (`Line1..Line3`) |

### 4.3 Mandatory Packing Invariants
1. **Sync `Item.dat` `NameAlt` (`f[13]`):** `197` items in original PC had `f[13] == f[4]` (`NameAlt == Name`) and were omitted from duplicate CSV export (while `33` differing `NameAlt` rows exist in CSV). `pack_mod.py` automatically syncs those `197` `f[13]` slots to the patched Thai `Name` (`f[4]`), bringing total patched fields to **`5,952`**.
2. **Force `Empty` CSV rows (`169` trailing wrap lines) to `""` (`\x00`):** Never skip empty `TH_PUA` cells during packing, otherwise the old English text (`EN_PC`) leaks onto the screen.
3. **Preserve macros & icons:** Never strip `<name>`, `<self>`, `<item ...>`, `<eyeclose>`, `<c ...>`, `</c>`, `%d`, `%s`, or button glyphs `ⓐ–ⓩ`.
4. **Always back up original game files (`bak_<timestamp>/`) before writing into a game directory.**

---

## 5. Verification Commands

```bash
# 1. Verify TH_Standard <-> TH_PUA integrity (0 diffs, 0 unmapped marks)
python tools/csv_to_pua.py --check-only

# 2. Rebuild fonts & pack fontTexture.nltx
python tools/build_fonts.py --nltx "path/to/clean/Data/Texture/fontTexture.nltx"

# 3. Pack all 7 .dat files + verify round-trip readback of all 5,755 CSV rows
python tools/pack_mod.py --game-dir "path/to/Yomawari Lost in the Dark" --install
```
