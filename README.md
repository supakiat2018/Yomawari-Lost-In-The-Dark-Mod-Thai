# Yomawari: Lost in the Dark — Thai Translation Mod (PC)

เครื่องมือและฐานข้อมูลคำแปลภาษาไทยสำหรับเกม **Yomawari: Lost in the Dark** เวอร์ชัน PC (ครอบคลุมเนื้อเรื่อง, UI, ไอเทม, ภารกิจ, ความทรงจำ, ถ้วยรางวัล และตั้งค่าปุ่มกด)

> **หมายเหตุสำคัญ (Important):** Repository นี้เก็บเฉพาะ **คำแปล CSV, ตาราง PUA, ฟอนต์ไทยต้นทางเสรี (`Lora-Medium.ttf`) และสคริปต์สร้างม็อด** เท่านั้น ไม่มีไฟล์ลิขสิทธิ์หรือไฟล์ขนาดใหญ่ (`fontTexture.nltx`, `.dat`, `.exe`) ของตัวเกมต้นฉบับ

---

## โครงสร้างโปรเจกต์

- `data/yomawari3_pc_thai.csv` — ตารางคำแปลครบทั้ง `5,755` แถว (`JP`, `EN_PC`, `TH_Standard`, `TH_PUA`, `Status`)
- `data/Mapping.json` — ตารางจับคู่คลัสเตอร์ภาษาไทย `2,208` ชุด → รหัส PUA (`U+F000–U+F89F`)
- `fonts/Lora-Medium.ttf` — ฟอนต์ไทย+PUA ต้นทาง (SIL Open Font License) สำหรับผสมลงในฟอนต์ของตัวเกม
- `tools/` — สคริปต์ Python สำหรับสร้างฟอนต์ ปรับข้อความ และแพ็กม็อดลงเกม:
  - `ks4_tool.py` — แตกไฟล์ `DSARC FL` (`fontTexture.nltx`) และถอดรหัส `YKCMP_V1` (Type 3 & Type 4)
  - `build_fonts.py` — ผสมฟอนต์ไทย+PUA ลงใน `fot-utrillopro-m`, `armedlemon`, `crayon_1-1` และแพ็กกลับเป็น `fontTexture.nltx`
  - `reflow_csv.py` — จัดตัดบรรทัดคำอธิบาย `Item.dat` / `Quest.dat` ที่ยาวเกินกรอบให้อัตโนมัติด้วย `pythainlp`
  - `csv_to_pua.py` — แปลง `TH_Standard` → `TH_PUA` ใน CSV ตาม `Mapping.json`
  - `pack_mod.py` — แพ็กไฟล์ `.dat` ทั้ง `7` ไฟล์ พร้อมระบบสำรองไฟล์เกมเดิมและ round-trip verify
- `AGENTS.md` — คู่มือทางเทคนิคฉบับเต็มสำหรับ AI Agent (โครงสร้างไบนารี, สเปกฟอนต์, และข้อควรระวัง)

---

## วิธีติดตั้งไลบรารีและสร้างม็อดลงเกม PC

### 1. ติดตั้งแพ็กเกจ Python
```bash
pip install -r requirements.txt
```

### 2. สร้าง `fontTexture.nltx` จากไฟล์เกมต้นฉบับ (สำรองไฟล์ต้นฉบับไว้ก่อน!)
```bash
python tools/build_fonts.py --nltx "C:\Path\To\Yomawari Lost in the Dark\Data\Texture\fontTexture.nltx"
```
สคริปต์จะ:
1. แตก `fontTexture.nltx` และถอดรหัส `.ks4` ทั้ง 3 ฟอนต์ (`fot-utrillopro-m`, `armedlemon`, `crayon_1-1`)
2. แทรก glyph ภาษาไทย + PUA จาก `fonts/Lora-Medium.ttf` (แปลง CFF→TrueType และสเกลตาม `unitsPerEm` อัตโนมัติ)
3. สร้างภาพตัวอย่างเช็กผลลัพธ์ `build/fonts/fonts_verify.png`
4. แพ็กไฟล์ `build/Data/Texture/fontTexture.nltx` ที่พร้อมใช้งาน

### 3. (ถ้ามีการแก้ไขคำแปลใน CSV) รีเฟรชคอลัมน์ PUA
```bash
# กรณีแก้ไขคำอธิบายไอเทม/ภารกิจให้จัดบรรทัดไม่ล้นกรอบ:
python tools/reflow_csv.py

# อัปเดตคอลัมน์ TH_PUA ให้ตรงกับ TH_Standard:
python tools/csv_to_pua.py
```

### 4. แพ็กไฟล์ `.dat` ทั้ง `7` ไฟล์และติดตั้งลงเกม
```bash
python tools/pack_mod.py --game-dir "C:\Path\To\Yomawari Lost in the Dark" --install
```
คำสั่ง `--install` จะ **สำรองไฟล์เกมเดิมไว้ใน `bak_<YYYYMMDD_HHMMSS>/` อัตโนมัติก่อนแก้ไขทุกครั้ง** จากนั้นจึงแพ็กและตรวจสอบย้อนกลับครบทั้ง `5,755` แถว (`5,952` ช่องข้อมูลรวม `Item.NameAlt`) ก่อนนำไปวางทับในโฟลเดอร์เกมครับ
