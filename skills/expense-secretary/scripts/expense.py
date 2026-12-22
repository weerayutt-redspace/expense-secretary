#!/usr/bin/env python3
"""สมุดค่าใช้จ่าย: บันทึก แก้ไข สรุป ทำการ์ดภาพ และส่งออก Excel/CSV

Run with -h, or `<command> -h`, for options. Only `card` needs Pillow and only
`export --format xlsx` needs openpyxl; everything else is standard library.
"""
import argparse
import base64
import csv
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

FIELDS = ["id", "book", "date", "item", "category", "amount", "receipt",
          "receipt_file", "note", "created_at", "status"]
BOOKS = {"personal": "ส่วนตัว", "company": "บริษัท"}
RECEIPTS = {"yes": "มี", "no": "ไม่มี", "pending": "รอส่ง"}
MONTHS = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
          "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
OVERVIEW_OVER = 20  # beyond this a full list stops being readable on a phone
ASSETS = Path(__file__).resolve().parent.parent / "assets"


class UserError(Exception):
    pass


# ---------- basics ----------
def now():
    # Cloud sandboxes run on UTC, which would file late-night expenses a day early.
    return datetime.now(timezone(timedelta(hours=float(os.environ.get("EXPENSE_UTC_OFFSET", "7")))))


def home():
    return Path(os.environ.get("EXPENSE_HOME") or Path.home() / "expense-secretary")


def ledger():
    return home() / "ledger.csv"


def parse_date(text):
    text = str(text).strip().lower()
    today = now().date()
    if text in ("today", "วันนี้"):
        return today
    if text in ("yesterday", "เมื่อวาน"):
        return today - timedelta(days=1)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", text)
        if not m:
            raise UserError(f"อ่านวันที่ไม่ออก: {text!r} (ใช้ YYYY-MM-DD หรือ วว/ดด/ปปปป)")
        d, mo, y = map(int, m.groups())
    if y >= 2400:
        y -= 543
    try:
        return date(y, mo, d)
    except ValueError:
        raise UserError(f"ไม่มีวันที่นี้ในปฏิทิน: {text!r}")


def parse_amount(text):
    clean = re.sub(r"[,\s฿]|บาท", "", str(text))
    try:
        value = Decimal(clean)
    except InvalidOperation:
        raise UserError(f"อ่านจำนวนเงินไม่ออก: {text!r}")
    if not value.is_finite() or value <= 0:
        raise UserError("จำนวนเงินต้องมากกว่า 0")
    if value != value.quantize(Decimal("0.01")):
        raise UserError("จำนวนเงินมีทศนิยมได้ไม่เกิน 2 ตำแหน่ง")
    return value.quantize(Decimal("0.01"))


def thai_date(d):
    return f"{d.day} {MONTHS[d.month - 1]} {d.year + 543}"


def money(v):
    return f"{v:,.2f}"


def clean(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def total(rows):
    return sum((r["amount"] for r in rows), Decimal("0.00"))


# ---------- storage ----------
def load():
    if not ledger().exists():
        return []
    with open(ledger(), encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(rows):
    home().mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=home(), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    try:
        os.replace(tmp, ledger())
    except PermissionError:
        os.unlink(tmp)
        raise UserError("ยังไม่ได้บันทึก: ไฟล์ ledger.csv ถูกเปิดค้างอยู่ (เช่นใน Excel) ปิดแล้วลองใหม่")


def keep_receipt(src, rid):
    src = Path(src).expanduser()
    if not src.is_file():
        raise UserError(f"ไม่พบไฟล์หลักฐาน: {src}")
    folder = home() / "receipts"
    folder.mkdir(parents=True, exist_ok=True)
    dst = folder / f"{rid}{src.suffix.lower()}"
    if src.resolve() != dst.resolve():
        shutil.copy2(src, dst)
    return f"receipts/{dst.name}"


def typed(r):
    return {**r, "date": parse_date(r["date"]), "amount": parse_amount(r["amount"])}


def rows_from_json(path):
    """{"personal": [[id,date,item,category,amount,receipt,note,...], ...], "company": [...]}"""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    out = []
    for book, values in data.items():
        if book not in BOOKS:
            raise UserError(f"ไม่รู้จักสมุด {book!r} ใช้ personal หรือ company")
        for n, v in enumerate(values, 1):
            v = [clean(x) for x in v] + [""] * 7
            if not any(v) or v[0] in ("ID", "รหัส"):
                continue
            try:
                out.append(typed({"book": book, "id": v[0], "date": v[1], "item": v[2],
                                  "category": v[3], "amount": v[4], "receipt": v[5], "note": v[6]}))
            except UserError as e:
                raise UserError(f"{BOOKS[book]} แถวที่ {n}: {e}")
    return out


# ---------- selecting ----------
def period(a):
    t = now().date()
    if a.start or a.end:
        if not (a.start and a.end):
            raise UserError("ต้องใส่ทั้ง --from และ --to")
        s, e, name = parse_date(a.start), parse_date(a.end), "ช่วงที่เลือก"
    elif a.period == "today":
        s, e, name = t, t, "วันนี้"
    elif a.period == "yesterday":
        s = e = t - timedelta(days=1)
        name = "เมื่อวาน"
    elif a.period in ("week", "last-week"):
        s = t - timedelta(days=t.weekday() + (7 if a.period == "last-week" else 0))
        e, name = s + timedelta(days=6), "สัปดาห์นี้" if a.period == "week" else "สัปดาห์ที่แล้ว"
    elif a.period == "month":
        s = t.replace(day=1)
        e, name = (s + timedelta(days=32)).replace(day=1) - timedelta(days=1), "เดือนนี้"
    elif a.period == "last-month":
        e = t.replace(day=1) - timedelta(days=1)
        s, name = e.replace(day=1), "เดือนที่แล้ว"
    elif a.period == "year":
        s, e, name = date(t.year, 1, 1), date(t.year, 12, 31), "ปีนี้"
    else:
        return None, None, "ทั้งหมด"
    if s > e:
        raise UserError("วันเริ่มต้องไม่เกินวันสิ้นสุด")
    return s, e, name


def select(a):
    rows = rows_from_json(a.rows) if a.rows else [typed(r) for r in load() if r["status"] != "deleted"]
    s, e, name = period(a)
    if s:
        rows = [r for r in rows if s <= r["date"] <= e]
    pool = rows
    if a.find:
        rows = [r for r in rows if a.find.lower() in
                f"{r['id']} {r['item']} {r['category']} {r['note']}".lower()]
        name += f" • “{a.find}”"
    want = [w.strip() for w in (a.category or "").split(",") if w.strip()]
    if want:
        hit = [r for r in rows if any(w.lower() == (r["category"] or "อื่นๆ").lower() for w in want)]
        if rows and not hit:
            known = ", ".join(sorted({r["category"] or "อื่นๆ" for r in pool}))
            print(f"ไม่พบหมวด {', '.join(want)} ในช่วงนี้ หมวดที่มีคือ: {known}", file=sys.stderr)
        rows = hit
        name += f" • หมวด {', '.join(want)}"
    if a.evidence:
        rows = [r for r in rows if (receipt_label(r) == "มี") == (a.evidence == "yes")]
        name += " • มีหลักฐาน" if a.evidence == "yes" else " • ยังไม่มีหลักฐาน"
    if a.min:
        rows = [r for r in rows if r["amount"] >= parse_amount(a.min)]
        name += f" • ตั้งแต่ {money(parse_amount(a.min))}"
    if a.max:
        rows = [r for r in rows if r["amount"] <= parse_amount(a.max)]
        name += f" • ไม่เกิน {money(parse_amount(a.max))}"
    rows.sort(key=lambda r: r["date"])
    span = "ทุกรายการ" if not s else thai_date(s) if s == e else f"{thai_date(s)} – {thai_date(e)}"
    books = list(BOOKS) if a.book == "both" else [a.book]
    return {b: [r for r in rows if r["book"] == b] for b in books}, name, span


def receipt_label(r):
    return RECEIPTS.get(r["receipt"], r["receipt"] or "ไม่มี")


def categories(rows):
    out = {}
    for r in rows:
        key = r["category"] or "อื่นๆ"
        out[key] = out.get(key, Decimal(0)) + r["amount"]
    return sorted(out.items(), key=lambda kv: -kv[1])


# ---------- card image ----------
UPPER, TONE = set("ิีึืั็ํ"), set("่้๊๋์")
LOWER, TALL = set("ฺุู"), set("ปฝฟฬ")


class Pen:
    """Draws Thai with correct mark stacking even where Pillow has no Raqm."""

    def __init__(self):
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            raise UserError("ทำการ์ดภาพไม่ได้เพราะไม่มี Pillow (pip install pillow) ใช้ตารางในแชทแทนได้")
        self.Image, self.Draw, self.Font, self.cache = Image, ImageDraw, ImageFont, {}

    def font(self, size, bold=False):
        key = size, bold
        if key not in self.cache:
            name = "Prompt-SemiBold.ttf" if bold else "Prompt-Regular.ttf"
            self.cache[key] = self.Font.truetype(str(ASSETS / name), size,
                                                 layout_engine=self.Font.Layout.BASIC)
        return self.cache[key]

    @staticmethod
    def safe(s):
        # The font has no emoji; dropping them beats printing empty boxes.
        return "".join(c for c in s if 32 <= ord(c) < 0x250 or 0xE00 <= ord(c) < 0xE5C or c in "–—…•“”‘’")

    def width(self, s, size, bold=False):
        f = self.font(size, bold)
        return sum(f.getlength(c) for c in self.safe(s) if c not in UPPER | TONE | LOWER)

    def text(self, d, x, y, s, size, fill, bold=False, align="left"):
        s, f = self.safe(s), self.font(size, bold)
        if align != "left":
            x -= self.width(s, size, bold) / (1 if align == "right" else 2)
        base = ""
        for i, c in enumerate(s):
            dx = dy = 0
            if c in UPPER | TONE:
                if base in TALL:
                    dx = -0.12 * size
                if c in TONE and (s[i - 1:i] in UPPER or s[i + 1:i + 2] == "ำ"):
                    dy = -0.21 * size
            elif c not in LOWER:
                base = c
            d.text((x + dx, y + dy), c, font=f, fill=fill)
            if c not in UPPER | TONE | LOWER:
                x += f.getlength(c)

    def fit(self, d, x, y, s, size, limit, fill):
        # Shrink before cutting: the dates at the end say what the total covers.
        while size > 19 and self.width(s, size) > limit:
            size -= 1
        self.text(d, x, y, self.wrap(s, size, limit, 1)[0], size, fill)

    def wrap(self, s, size, limit, lines=2):
        # Clusters keep a vowel or tone mark on the same line as its consonant.
        parts = re.findall(r"[เแโใไ]?[^ัิ-ฺ็-๎ะาำ][ัิ-ฺ็-๎ะาำ]*|.", self.safe(s))
        out, line = [], ""
        for p in parts:
            if line and self.width(line + p, size) > limit:
                cut = line.rfind(" ")
                if cut > len(line) * 0.5:
                    out.append(line[:cut])
                    line = line[cut + 1:] + p
                else:
                    out.append(line)
                    line = p.lstrip()
            else:
                line += p
        out.append(line)
        if len(out) > lines:
            out = out[:lines]
            out[-1] = out[-1].rstrip()[:-1].rstrip("เแโใไ") + "…"
        return out


THEME = {"personal": ("#0F766E", "#E6F4F1"), "company": ("#1E3A8A", "#E8EDFA"), "both": ("#334155", "#EEF2F6")}
INK, MUTED, LINE = "#1F2937", "#6B7280", "#E5E7EB"


def draw_overview(groups, name, span, out):
    """One image for busy periods: subtotals, spending over time, categories, biggest items."""
    pen, W, M = Pen(), 1080, 56
    every = [r for rows in groups.values() for r in rows]
    both = len(groups) > 1
    main = THEME["both" if both else next(iter(groups))][0]
    img = pen.Image.new("RGB", (W, 2600), "white")
    d = pen.Draw.Draw(img)
    d.rectangle((0, 0, W, 330), fill=main)
    pen.text(d, M, 38, "ค่าใช้จ่าย" + ("ส่วนตัว + บริษัท" if both else BOOKS[next(iter(groups))]), 40, "white", True)
    pen.fit(d, M, 100, f"{name} • {span}", 29, W - 2 * M, "#E5E7EB")
    pen.text(d, M, 165, "ยอดรวม", 29, "#E5E7EB")
    pen.text(d, W - M, 178, f"{len(every)} รายการ", 29, "#E5E7EB", align="right")
    pen.text(d, M, 205, f"{money(total(every))} บาท", 68, "white", True)
    y = 360
    if both:
        half = (W - 2 * M - 24) // 2
        for i, (b, rows) in enumerate(groups.items()):
            x = M + i * (half + 24)
            d.rounded_rectangle((x, y, x + half, y + 150), 16, fill=THEME[b][1])
            pen.text(d, x + 24, y + 14, f"{BOOKS[b]} • {len(rows)} รายการ", 27, THEME[b][0])
            pen.text(d, x + 24, y + 62, money(total(rows)), 42, THEME[b][0], True)
        y += 180

    # Columns: one per day, or one per month once the entries span more than two months.
    first, last = min(r["date"] for r in every), max(r["date"] for r in every)
    if (last - first).days <= 62:
        keys = [first + timedelta(days=i) for i in range((last - first).days + 1)]
        label, bucket, head = (lambda k: str(k.day)), (lambda x: x), "รายวัน"
    else:
        keys, k = [], first.replace(day=1)
        while k <= last:
            keys.append(k)
            k = (k + timedelta(days=32)).replace(day=1)
        label, bucket, head = (lambda k: MONTHS[k.month - 1]), (lambda x: x.replace(day=1)), "รายเดือน"
    sums = {k: {b: Decimal(0) for b in groups} for k in keys}
    for b, rows in groups.items():
        for r in rows:
            sums[bucket(r["date"])][b] += r["amount"]
    peak = max(keys, key=lambda k: sum(sums[k].values()))
    top = sum(sums[peak].values())
    when = thai_date(peak) if head == "รายวัน" else f"{MONTHS[peak.month - 1]} {peak.year + 543}"
    pen.text(d, M, y, "ยอด" + head, 30, INK, True)
    pen.text(d, W - M, y + 3, f"สูงสุด {when}: {money(top)}", 25, MUTED, align="right")
    y += 64
    step, tall = (W - 2 * M) / len(keys), 230
    wide = min(step * 0.7, 70)
    every_n = -(-len(keys) // 16)
    for i, k in enumerate(keys):
        cx, foot = M + step * (i + 0.5), y + tall
        for b in groups:
            v = sums[k][b]
            if v:
                h = max(3, float(v / top) * tall)
                d.rectangle((cx - wide / 2, foot - h, cx + wide / 2, foot), fill=THEME[b][0])
                foot -= h
        if i % every_n == 0:
            pen.text(d, cx, y + tall + 8, label(k), 21, MUTED, align="center")
    d.line((M, y + tall, W - M, y + tall), fill="#9CA3AF", width=2)
    y += tall + 66

    pen.text(d, M, y, "แยกตามหมวด", 30, INK, True)
    y += 56
    cats = categories(every)
    if len(cats) > 8:
        cats = cats[:7] + [("หมวดที่เหลือ", sum(v for _, v in cats[7:]))]
    big = max(v for _, v in cats)
    for c, v in cats:
        pen.text(d, M, y, pen.wrap(c, 27, 270, 1)[0], 27, INK)
        d.rounded_rectangle((M + 290, y + 14, M + 290 + max(12, int(340 * v / big)), y + 32), 4, fill=main)
        pen.text(d, W - M, y, f"{money(v)}  ({v * 100 / total(every):.0f}%)", 27, INK, align="right")
        y += 50
    y += 20
    pen.text(d, M, y, "5 รายการที่จ่ายสูงสุด", 30, INK, True)
    y += 56
    for r in sorted(every, key=lambda r: -r["amount"])[:5]:
        amt = money(r["amount"])
        pen.text(d, M, y, pen.wrap(r["item"], 28, W - 2 * M - pen.width(amt, 30, True) - 36, 1)[0], 28, INK)
        pen.text(d, W - M, y - 1, amt, 30, INK, True, "right")
        pen.text(d, M, y + 40, f"{thai_date(r['date'])} • {BOOKS[r['book']]} • {r['category'] or 'อื่นๆ'}", 23, MUTED)
        y += 80
        d.line((M, y, W - M, y), fill=LINE, width=2)
        y += 12
    y += 14
    missing = sum(receipt_label(r) != "มี" for r in every)
    if missing:
        pen.text(d, W / 2, y, f"ยังไม่มีหลักฐาน {missing} รายการ", 25, MUTED, align="center")
        y += 42
    pen.text(d, W / 2, y, f"สรุปเมื่อ {thai_date(now().date())} {now():%H:%M} น.", 23, MUTED, align="center")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.crop((0, 0, W, y + 60)).save(out)
    return [out]


def draw_cards(groups, name, span, out, per_page):
    pen, W, M = Pen(), 1080, 56
    items = []
    for b, rows in groups.items():
        items.append(("book", b, rows))
        items += [("row", b, r) for r in rows] or [("empty", b, None)]
    pages, page, n = [], [], 0
    for it in items:
        if it[0] == "row" and n >= per_page:
            pages.append(page)
            page, n = [("cont", it[1], None)], 0
        elif it[0] == "book" and n >= per_page - 1:
            pages.append(page)
            page, n = [], 0
        page.append(it)
        n += it[0] != "cont"
    pages.append(page)

    every = [r for rows in groups.values() for r in rows]
    main, _ = THEME["both" if len(groups) > 1 else next(iter(groups))]
    title = "ค่าใช้จ่าย" + ("ส่วนตัว + บริษัท" if len(groups) > 1 else BOOKS[next(iter(groups))])
    paths = []
    for no, page in enumerate(pages, 1):
        last = no == len(pages)
        img = pen.Image.new("RGB", (W, 700 + 150 * len(page) + 60 * 12), "white")
        d = pen.Draw.Draw(img)
        d.rectangle((0, 0, W, 330), fill=main)
        pen.text(d, M, 38, title, 40, "white", True)
        suffix = f"  ({no}/{len(pages)})" if len(pages) > 1 else ""
        pen.fit(d, M, 100, f"{name} • {span}{suffix}", 29, W - 2 * M, "#E5E7EB")
        pen.text(d, M, 165, "ยอดรวม", 29, "#E5E7EB")
        pen.text(d, W - M, 178, f"{len(every)} รายการ", 29, "#E5E7EB", align="right")
        pen.text(d, M, 205, f"{money(total(every))} บาท", 68, "white", True)
        y = 360
        for kind, b, val in page:
            color, tint = THEME[b]
            if kind in ("book", "cont"):
                if len(groups) > 1 or kind == "cont":
                    d.rounded_rectangle((M - 16, y, W - M + 16, y + 66), 14, fill=tint)
                    pen.text(d, M, y + 11, BOOKS[b] + (" (ต่อ)" if kind == "cont" else ""), 30, color, True)
                    if kind == "book":
                        pen.text(d, W - M, y + 11, money(total(val)), 30, color, True, "right")
                    y += 84
            elif kind == "empty":
                pen.text(d, W / 2, y + 10, "ไม่มีรายการในช่วงนี้", 30, MUTED, align="center")
                y += 80
            else:
                amt = money(val["amount"])
                room = W - 2 * M - pen.width(amt, 34, True) - 36
                pen.text(d, W - M, y - 1, amt, 34, INK, True, "right")
                for line in pen.wrap(val["item"], 32, room):
                    pen.text(d, M, y, line, 32, INK)
                    y += 46
                meta = [thai_date(val["date"]), val["category"] or "อื่นๆ", "หลักฐาน: " + receipt_label(val)]
                pen.text(d, M, y + 1, pen.wrap(" • ".join(meta), 25, W - 2 * M, 1)[0], 25, MUTED)
                y += 50
                d.line((M, y, W - M, y), fill=LINE, width=2)
                y += 16
        if last and every:
            y += 14
            pen.text(d, M, y, "แยกตามหมวด", 30, INK, True)
            y += 56
            cats = categories(every)
            if len(cats) > 8:
                cats = cats[:7] + [("หมวดที่เหลือ", sum(v for _, v in cats[7:]))]
            top = max(v for _, v in cats)
            for c, v in cats:
                pen.text(d, M, y, pen.wrap(c, 27, 270, 1)[0], 27, INK)
                bar = max(12, int(380 * v / top))
                d.rounded_rectangle((M + 290, y + 14, M + 290 + bar, y + 32), 4, fill=main)
                pen.text(d, W - M, y, money(v), 27, INK, align="right")
                y += 50
        y += 16
        pen.text(d, W / 2, y, f"สรุปเมื่อ {thai_date(now().date())} {now():%H:%M} น.", 23, MUTED, align="center")
        p = out if len(pages) == 1 else out.with_name(f"{out.stem}-{no}{out.suffix}")
        p.parent.mkdir(parents=True, exist_ok=True)
        img.crop((0, 0, W, y + 60)).save(p)
        paths.append(p)
    return paths


# ---------- export ----------
HEAD = ["ลำดับ", "วันที่", "รายละเอียด", "หมวด", "หลักฐาน", "หมายเหตุ", "จำนวนเงิน (บาท)"]


def literal(s):
    # Text such as "=1+1" must reach a spreadsheet as text, never as a formula.
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def export_csv(groups, name, span, out):
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([HEAD[0], "สมุด", "วันที่", "รายละเอียด", "หมวด"] + HEAD[4:])
        n = 0
        for b, rows in groups.items():
            for r in rows:
                n += 1
                w.writerow([n, BOOKS[b], r["date"].strftime("%d/%m/%Y"), literal(r["item"]), literal(r["category"]),
                            receipt_label(r), literal(r["note"]), r["amount"]])
        if len(groups) > 1:
            for b, rows in groups.items():
                w.writerow(["", "", "", f"รวม{BOOKS[b]}", "", "", "", total(rows)])
        w.writerow(["", "", "", "ยอดรวมทั้งหมด", "", "", "", total([r for g in groups.values() for r in g])])


def split(groups, field):
    """[(title, book, rows)]: one section per value, and per book where both have it."""
    if not field or field == "book":
        return [(BOOKS[b], b, rows) for b, rows in groups.items()]

    def key(r):
        return r["date"].isoformat()[:7 if field == "month" else 10] if field in ("month", "day") else r["category"] or "อื่นๆ"

    values = sorted({key(r) for rows in groups.values() for r in rows})
    out = []
    for v in values:
        parts = [(b, [r for r in rows if key(r) == v]) for b, rows in groups.items()]
        parts = [(b, rows) for b, rows in parts if rows]
        label = f"{MONTHS[int(v[5:]) - 1]} {int(v[:4]) + 543}" if field == "month" else \
            thai_date(date.fromisoformat(v)) if field == "day" else v
        out += [(f"{label} ({BOOKS[b]})" if len(parts) > 1 else label, b, rows) for b, rows in parts]
    return out


def tab_name(title, used):
    base = re.sub(r"[\[\]:*?/\\']", "-", title).strip()[:28] or "-"
    name, n = base, 2
    while name.lower() in used:
        name, n = f"{base[:25]} {n}", n + 1
    used.add(name.lower())
    return name


def export_xlsx(sections, name, span, out):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    except ImportError:
        raise UserError("ทำไฟล์ Excel ไม่ได้เพราะไม่มี openpyxl (pip install openpyxl) ส่งออกเป็น CSV แทนได้")
    wb = Workbook()
    wb.remove(wb.active)
    thin = Side(style="thin", color="BFC5CE")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)

    def font(**k):
        return Font(name="Tahoma", size=k.pop("size", 10), **k)

    def page(ws, widths):
        for col, wd in zip("ABCDEFG", widths):
            ws.column_dimensions[col].width = wd
        ws.sheet_view.showGridLines = False
        ws.page_setup.paperSize, ws.page_setup.orientation = 9, "portrait"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_options.horizontalCentered = True
        ws.page_margins.left = ws.page_margins.right = 0.4
        ws.page_margins.top, ws.page_margins.bottom = 0.5, 0.6
        ws.oddFooter.center.text = "หน้า &P / &N"

    refs = []
    used = {"สรุปรวม"}
    for title, b, rows in sections:
        tab = tab_name(title, used)
        ws = wb.create_sheet(tab)
        page(ws, [7, 13, 34, 15, 10, 20, 17])
        ws["A1"], ws["A2"] = "รายการค่าใช้จ่าย" + (BOOKS[b] if title == BOOKS[b] else f"{BOOKS[b]}: {title}"), f"{name}: {span}"
        ws["A1"].font, ws["A2"].font = font(size=16, bold=True), font(color="6B7280")
        for c, h in enumerate(HEAD, 1):
            x = ws.cell(4, c, h)
            x.font, x.border = font(bold=True, color="FFFFFF"), box
            x.fill = PatternFill("solid", fgColor=THEME[b][0][1:])
            x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.row_dimensions[4].height = 24
        for i, r in enumerate(rows, 1):
            vals = [i, r["date"], r["item"], r["category"], receipt_label(r), r["note"], r["amount"]]
            for c, v in enumerate(vals, 1):
                x = ws.cell(4 + i, c, v)
                if isinstance(v, str):
                    x.data_type = "s"
                x.font, x.border = font(), box
                x.alignment = Alignment(vertical="top", wrap_text=c in (3, 4, 6),
                                        horizontal="center" if c in (1, 2, 5) else "right" if c == 7 else "left")
            ws.cell(4 + i, 2).number_format = "dd/mm/yyyy"
            ws.cell(4 + i, 7).number_format = "#,##0.00"
            need = max(-(-len(r["item"]) // 30), -(-len(r["note"]) // 17), -(-len(r["category"]) // 13), 1)
            ws.row_dimensions[4 + i].height = 4 + 15 * need
        end = 5 + len(rows)
        ws.merge_cells(start_row=end, start_column=1, end_row=end, end_column=6)
        ws.cell(end, 1, "ยอดรวม").alignment = Alignment(horizontal="right", vertical="center")
        ws.cell(end, 7, f"=SUM(G5:G{end - 1})" if rows else 0).number_format = "#,##0.00"
        for c in range(1, 8):
            x = ws.cell(end, c)
            x.font, x.border = font(size=11, bold=True), box
            x.fill = PatternFill("solid", fgColor=THEME[b][1][1:])
            x.alignment = Alignment(horizontal="right", vertical="center")
        ws.row_dimensions[end].height = 22
        if b == "company":
            for col, who in ((2, "ผู้เบิก"), (5, "ผู้อนุมัติ")):
                ws.cell(end + 3, col, f"{who} ..............................................").font = font()
                ws.cell(end + 5, col, "วันที่ ........../........../..........").font = font()
        ws.freeze_panes, ws.print_title_rows = "A5", "4:4"
        ws.print_area = f"A1:G{end + (5 if b == 'company' else 0)}"
        refs.append((title, f"'{tab}'!G{end}"))
    if len(sections) > 1:
        ws = wb.create_sheet("สรุปรวม", 0)
        page(ws, [30, 22])
        ws["A1"], ws["A2"] = "สรุปค่าใช้จ่าย", f"{name}: {span}"
        ws["A1"].font, ws["A2"].font = font(size=16, bold=True), font(color="6B7280")
        lines = [(n, "=" + ref) for n, ref in refs] + [("ยอดรวมทั้งหมด", f"=SUM(B4:B{3 + len(refs)})")]
        for i, (n, v) in enumerate(lines, 4):
            for c, val in ((1, n), (2, v)):
                x = ws.cell(i, c, val)
                x.font, x.border = font(size=11, bold=i == 3 + len(lines)), box
            ws.cell(i, 2).number_format = "#,##0.00"
        ws.print_area = f"A1:B{3 + len(lines)}"
    wb.active = 0
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        wb.save(out)
    except PermissionError:
        raise UserError(f"เขียนไฟล์ไม่ได้ อาจเปิดค้างอยู่ใน Excel: {out}")


# ---------- commands ----------
def cmd_where(a):
    cloud = os.environ.get("CLAUDE_CODE_REMOTE") == "true" or Path("/mnt/skills").exists()
    print(json.dumps({"today": now().date().isoformat(), "time": f"{now():%H:%M}", "ledger": str(ledger()),
                      "exists": ledger().exists(), "entries": sum(r["status"] != "deleted" for r in load()),
                      "temporary_machine": cloud}, ensure_ascii=False))


def show(r, verb):
    d = parse_date(r["date"])
    print(f"{verb} {r['id']} | {BOOKS[r['book']]} | {thai_date(d)} | {r['item']} | {r['category']} | "
          f"{money(Decimal(r['amount']))} บาท | หลักฐาน: {receipt_label(r)}")
    same = [typed(x) for x in load() if x["status"] != "deleted" and x["book"] == r["book"]]
    print(f"รวม{BOOKS[r['book']]}วันที่ {thai_date(d)}: {money(total([x for x in same if x['date'] == d]))} บาท")


def check_date(d, allow):
    if d > now().date() and not allow:
        raise UserError(f"{thai_date(d)} เป็นวันในอนาคต ถ้าถูกต้องให้ใส่ --allow-future")
    return d.isoformat()


def cmd_add(a):
    rows, d, amt = load(), check_date(parse_date(a.date), a.allow_future), parse_amount(a.amount)
    item = clean(a.item)
    if not item:
        raise UserError("ต้องมีรายละเอียดรายการ")
    twin = [r for r in rows if r["status"] != "deleted" and r["book"] == a.book and r["date"] == d
            and Decimal(r["amount"]) == amt]
    if twin and not a.force:
        raise UserError("ยังไม่ได้บันทึก: อาจซ้ำกับ " + ", ".join(f"{r['id']} {r['item']}" for r in twin)
                        + " (วันและยอดเดียวกัน) ถ้าเป็นคนละรายการให้ใส่ --force")
    prefix = ("P" if a.book == "personal" else "C") + d.replace("-", "")[2:]
    used = [int(r["id"].rsplit("-", 1)[1]) for r in rows if r["id"].startswith(prefix + "-")]
    rid = f"{prefix}-{max(used, default=0) + 1:02d}"
    kept = keep_receipt(a.receipt_file, rid) if a.receipt_file else ""
    r = dict(zip(FIELDS, [rid, a.book, d, item, clean(a.category), str(amt), "yes" if kept else a.receipt,
                          kept, clean(a.note), now().isoformat(timespec="seconds"), "active"]))
    save(rows + [r])
    show(r, "บันทึกแล้ว")


def find(rows, rid):
    for r in rows:
        if r["id"].lower() == rid.lower():
            return r
    raise UserError(f"ไม่พบรายการ {rid}")


def brief(r):
    return (f"{BOOKS[r['book']]} | {thai_date(parse_date(r['date']))} | {r['item']} | {r['category']} | "
            f"{money(Decimal(r['amount']))} บาท | หลักฐาน: {receipt_label(r)}" + (f" | {r['note']}" if r["note"] else ""))


def cmd_edit(a):
    rows = load()
    r = find(rows, a.id)
    old = dict(r)
    if r["status"] == "deleted":
        raise UserError(f"{r['id']} ถูกลบอยู่ ใช้ restore ก่อน")
    if a.date:
        r["date"] = check_date(parse_date(a.date), a.allow_future)
    if a.amount:
        r["amount"] = str(parse_amount(a.amount))
    for k in ("book", "item", "category", "receipt", "note"):
        if getattr(a, k) is not None:
            r[k] = clean(getattr(a, k))
    if not r["item"]:
        raise UserError("ต้องมีรายละเอียดรายการ")
    if a.receipt_file:
        if not Path(a.receipt_file).expanduser().is_file():
            raise UserError(f"ไม่พบไฟล์หลักฐาน: {a.receipt_file}")
        r["receipt"] = "yes"
    # Attaching evidence that was missing overwrites nothing, so it needs no confirmation.
    adds_only = (not old["receipt_file"] and r["receipt"] == "yes"
                 and all(r[k] == old[k] for k in FIELDS if k != "receipt"))
    if not (a.confirmed_twice or adds_only):
        print(f"ยังไม่ได้แก้ {r['id']}\nเดิม: {brief(old)}\nใหม่: {brief(r)}\n"
              "ต้องให้ผู้ใช้ยืนยันครบ 2 ครั้งก่อน แล้วรันซ้ำพร้อม --confirmed-twice")
        return
    if a.receipt_file:
        r["receipt_file"] = keep_receipt(a.receipt_file, r["id"])
    save(rows)
    show(r, "แก้แล้ว")


def cmd_status(a):
    rows = load()
    r = find(rows, a.id)
    if a.cmd == "delete" and not a.confirmed_twice:
        print(f"ยังไม่ได้ลบ {r['id']}\nจะลบ: {brief(r)}\n"
              "ต้องให้ผู้ใช้ยืนยันครบ 2 ครั้งก่อน แล้วรันซ้ำพร้อม --confirmed-twice")
        return
    r["status"] = "deleted" if a.cmd == "delete" else "active"
    save(rows)
    show(r, "ลบแล้ว (กู้คืนได้)" if a.cmd == "delete" else "กู้คืนแล้ว")


def cmd_summary(a):
    groups, name, span = select(a)
    every = [r for g in groups.values() for r in g]
    print(f"**{name}** ({span})\n")
    for b, rows in groups.items():
        print(f"**{BOOKS[b]}** {len(rows)} รายการ รวม {money(total(rows))} บาท\n")
        if rows and not a.totals_only:
            print("| วันที่ | รายละเอียด | หมวด | หลักฐาน | บาท | รหัส |\n|---|---|---|---|--:|---|")
            for r in rows:
                esc = [str(x).replace("|", "/") for x in (thai_date(r["date"]), r["item"], r["category"] or "อื่นๆ",
                                                        receipt_label(r), money(r["amount"]), r["id"])]
                print("| " + " | ".join(esc) + " |")
            print()
    if len(groups) > 1:
        print(f"**รวมทั้งหมด {money(total(every))} บาท**\n")
    print("ตามหมวด: " + (", ".join(f"{c} {money(v)}" for c, v in categories(every)) or "-"))
    missing = [r["id"] for r in every if receipt_label(r) != "มี"]
    if missing:
        print(f"ยังไม่มีหลักฐาน {len(missing)} รายการ: " + ", ".join(missing[:10]) + (" …" if len(missing) > 10 else ""))


def cmd_card(a):
    groups, name, span = select(a)
    out = Path(a.out) if a.out else home() / "output" / f"card-{now():%Y%m%d-%H%M%S}.png"
    count = sum(map(len, groups.values()))
    overview = count and (a.style == "overview" or a.style == "auto" and count > OVERVIEW_OVER)
    for p in draw_overview(groups, name, span, out) if overview else draw_cards(groups, name, span, out, a.per_page):
        print(p.resolve())
    if overview:
        print(f"ภาพนี้เป็นภาพรวมของ {count} รายการ ส่งไฟล์รายการครบเฉพาะเมื่อผู้ใช้ขอ")


def cmd_shrink(a):
    """Readable copy small enough to pass through a connector call."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise UserError("ย่อรูปไม่ได้เพราะไม่มี Pillow (pip install pillow)")
    import io
    try:
        img = ImageOps.exif_transpose(Image.open(a.image))
        img.load()
    except (OSError, ValueError) as e:
        raise UserError(f"เปิดรูปไม่ได้ (ใช้ได้กับ JPG, PNG, WebP): {e}")
    img = ImageOps.autocontrast(ImageOps.grayscale(img.convert("RGB")), cutoff=1)
    data = None
    for width in (900, 760, 640, 540, 460, 380):
        w = min(width, img.width)
        # Long receipts must not lose their width, so only the width is limited.
        small = img.resize((w, max(1, round(img.height * w / img.width))), Image.Resampling.LANCZOS)
        for quality in (45, 30, 18):
            buf = io.BytesIO()
            small.save(buf, "WEBP", quality=quality, method=6)
            if buf.tell() <= a.max_kb * 1024:
                data = buf.getvalue()
                break
        if data:
            break
    if not data:
        raise UserError(f"ย่อให้เล็กกว่า {a.max_kb} KB แล้วยังอ่านออกไม่ได้ ให้ผู้ใช้เก็บรูปต้นฉบับใน Drive เอง")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    print(f"{out.resolve()} | {small.width}x{small.height} | {len(data)} bytes")
    print(base64.b64encode(data).decode())


def cmd_export(a):
    groups, name, span = select(a)
    if not any(groups.values()):
        raise UserError("ไม่มีรายการตามที่เลือก จึงไม่ได้สร้างไฟล์")
    sections = split(groups, a.split_by)
    stamp = f"expenses-{now():%Y%m%d-%H%M%S}"
    if a.separate_files:
        if not a.split_by:
            raise UserError("--separate-files ต้องใช้คู่กับ --split-by")
        folder, used = Path(a.out) if a.out else home() / "output" / stamp, set()
        jobs = [(folder / f"{re.sub(r'[<>|\"]', '-', tab_name(t, used))}.{a.format}", [(t, b, rows)])
                for t, b, rows in sections]
    else:
        if a.format == "csv" and a.split_by not in (None, "book"):
            raise UserError("CSV มีหลายแท็บไม่ได้ ให้ใช้ xlsx หรือเพิ่ม --separate-files")
        jobs = [(Path(a.out) if a.out else home() / "output" / f"{stamp}.{a.format}", sections)]
    for out, part in jobs:
        if a.format == "xlsx":
            export_xlsx(part, name, span, out)
        else:
            by_book = {}
            for _, b, rows in part:
                by_book.setdefault(b, []).extend(rows)
            export_csv(by_book, name, span, out)
        rows = [r for _, _, part_rows in part for r in part_rows]
        print(f"{out.resolve()} | {len(rows)} รายการ | {money(total(rows))} บาท")
        for t, b, part_rows in part if len(part) > 1 else []:
            print(f"  {t}: {len(part_rows)} รายการ {money(total(part_rows))} บาท")


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("where", help="วันนี้วันที่เท่าไหร่ และสมุดอยู่ที่ไหน").set_defaults(f=cmd_where)

    def entry(p, new):
        p.add_argument("--book", choices=BOOKS, required=new)
        p.add_argument("--date", required=new)
        p.add_argument("--item", required=new)
        p.add_argument("--amount", required=new)
        p.add_argument("--category", default="อื่นๆ" if new else None)
        p.add_argument("--receipt", choices=RECEIPTS, default="no" if new else None)
        p.add_argument("--receipt-file")
        p.add_argument("--note", default="" if new else None)
        p.add_argument("--allow-future", action="store_true")

    p = sub.add_parser("add", help="บันทึกรายการใหม่")
    entry(p, True)
    p.add_argument("--force", action="store_true", help="ยืนยันว่าไม่ซ้ำ")
    p.set_defaults(f=cmd_add)
    p = sub.add_parser("edit", help="แก้รายการ")
    p.add_argument("id")
    entry(p, False)
    p.add_argument("--confirmed-twice", action="store_true", help="ผู้ใช้ตอบยืนยันแล้ว 2 ข้อความแยกกัน")
    p.set_defaults(f=cmd_edit)
    for c in ("delete", "restore"):
        p = sub.add_parser(c)
        p.add_argument("id")
        if c == "delete":
            p.add_argument("--confirmed-twice", action="store_true", help="ผู้ใช้ตอบยืนยันแล้ว 2 ข้อความแยกกัน")
        p.set_defaults(f=cmd_status)
    for c, f in (("summary", cmd_summary), ("card", cmd_card), ("export", cmd_export)):
        p = sub.add_parser(c)
        p.add_argument("--book", choices=[*BOOKS, "both"], default="both")
        p.add_argument("--period", default="month", choices=["today", "yesterday", "week", "last-week", "month",
                                                             "last-month", "year", "all"])
        p.add_argument("--from", dest="start")
        p.add_argument("--to", dest="end")
        p.add_argument("--rows", help="JSON จาก Google Sheets แทนสมุดในเครื่อง")
        p.add_argument("--find", help="เฉพาะรายการที่มีคำนี้ในรายละเอียด หมวด หมายเหตุ หรือรหัส")
        p.add_argument("--category", help="หลายหมวดคั่นด้วย ,")
        p.add_argument("--evidence", choices=["yes", "missing"])
        p.add_argument("--min")
        p.add_argument("--max")
        if c == "summary":
            p.add_argument("--totals-only", action="store_true", help="ไม่พิมพ์ทีละรายการ")
        else:
            p.add_argument("--out")
        if c == "card":
            p.add_argument("--style", choices=["auto", "detail", "overview"], default="auto")
            p.add_argument("--per-page", type=int, default=15)
        if c == "export":
            p.add_argument("--format", choices=["xlsx", "csv"], required=True)
            p.add_argument("--split-by", choices=["book", "category", "day", "month"], help="แยกชีตในไฟล์ตามค่านี้")
            p.add_argument("--separate-files", action="store_true", help="แยกเป็นคนละไฟล์แทนแยกชีต")
        p.set_defaults(f=f)
    p = sub.add_parser("shrink", help="ย่อรูปบิลสำหรับเก็บใน Drive")
    p.add_argument("image")
    p.add_argument("--out", required=True)
    p.add_argument("--max-kb", type=float, default=8)
    p.set_defaults(f=cmd_shrink)
    a = ap.parse_args()
    try:
        a.f(a)
    except UserError as e:
        print(f"ผิดพลาด: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
