# เลขาค่าใช้จ่าย สำหรับ Claude

พิมพ์หรือพูดว่า "บันทึกค่าใช้จ่าย ค่าข้าว 500 บาท" แล้วเลขาจัดการให้ แยกสมุดส่วนตัวกับบริษัท ถามกลับเมื่อข้อมูลไม่ครบ สรุปเป็นการ์ดภาพ และส่งออก Excel/CSV

## ติดตั้ง (เลือกทางเดียว)

**ใช้ในแอป Claude รวมถึงมือถือ:** เปิด claude.ai ในเบราว์เซอร์ → Customize → Plugins → Add → Add marketplace ใส่ชื่อนี้ แล้วเพิ่มปลั๊กอิน expense-secretary

```
weerayutt-redspace/expense-secretary
```

**ใช้ใน Claude Code บนคอม:** วางสองคำสั่งนี้ในเทอร์มินัล แล้วเปิดแชทใหม่

```
claude plugin marketplace add weerayutt-redspace/expense-secretary
```

```
claude plugin install expense-secretary@expense-secretary-th
```

## ข้อมูลของคุณอยู่ที่ไหน

ผู้ทำสกิลมองไม่เห็นข้อมูลของคุณ แต่ละคนมีสมุดของตัวเอง

- Claude Code บนคอม: โฟลเดอร์ `expense-secretary` ในโฟลเดอร์ผู้ใช้
- แอปแชท มือถือ หรือคลาวด์: Google Sheets ของคุณเอง สร้างชีตเปล่าชื่อ "เลขาค่าใช้จ่าย" เชื่อม connector ของ Google Sheets แล้วส่งลิงก์ให้เลขาครั้งแรกครั้งเดียว

## ลองพูด

- ลงบริษัท ค่าน้ำมัน 1,200 เมื่อวาน (แนบรูปสลิปได้)
- วันนี้ใช้ไปเท่าไหร่ / สรุปเดือนนี้ / เดือนนี้ค่ากาแฟเท่าไหร่
- แก้หรือลบรายการ (ถามยืนยัน 2 ครั้ง)
- ส่งออก Excel เดือนนี้ไปปริ้นท์

ฟอนต์ Prompt โดย Cadson Demak ใช้ตามสัญญา SIL Open Font License
