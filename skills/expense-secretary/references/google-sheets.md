# Using a Google Sheet as the ledger

Use this when files on the machine do not last (cloud sessions, the Claude chat app) or the user wants the same ledger on every device. It needs the Google Sheets connector. If its tools are missing, ask the user to connect Google Sheets in Claude's connector settings.

## Setup, once per user

1. If a connector tool can create a spreadsheet, offer to create one named **เลขาค่าใช้จ่าย** and do it once they agree. Otherwise ask them to create a blank Google Sheet with that name and paste its link here.
2. Read the sheet first. If it already holds other data, do not touch those tabs.
3. Add two tabs, `ส่วนตัว` and `บริษัท`. In each, format columns A to H as TEXT except E, **before** writing anything. Otherwise Google may turn dates into its own local format, and 03/12 becomes ambiguous.
4. Write the header in row 1 and freeze it:
   `ID | วันที่ | รายละเอียด | หมวด | จำนวนเงิน | หลักฐาน | หมายเหตุ | บันทึกเมื่อ`
5. So that new chats can find it: save the link to memory if this app has memory, and suggest adding this line to their Claude personal preferences: `สมุดค่าใช้จ่ายของฉัน: <link>`

## Recording

The rules in SKILL.md stay the same. Only the writing differs:

- Read the tab first, to choose the next ID and to look for a duplicate (same date and amount → ask).
- ID: `P` or `C` + YYMMDD + `-` + a two-digit running number, for example `P261222-01`.
- Append one row: date as `2026-12-22`, amount as a plain number, evidence as `มี`, `ไม่มี` or `รอส่ง`, and the current time last. Put an apostrophe before text that starts with `=`, `+`, `-` or `@`.
- Pictures cannot be stored in the sheet through the connector. Record the shop and reference number in หมายเหตุ, and suggest that the user keep the original.
- Read the row back before saying it is saved.

## Editing and deleting

Ask for the same two confirmations as in SKILL.md; no script stops you here, so take care. Read the row again right before changing it, because row numbers move. To delete, move the row to a tab named `ถังขยะ` (create it if needed): write it there, check that it arrived, then remove it from the original tab. That keeps it recoverable.

## Summaries, cards and exports

Read `A:H` of each tab needed and save the values as they are to a temporary JSON file:

```json
{"personal": [["P261222-01", "2026-12-22", "ค่าข้าว", "อาหาร", 500, "ไม่มี", ""]], "company": []}
```

Then add `--rows that-file.json` to `summary`, `card` or `export`. The other options are the same. Let the script do the adding up.

If the script cannot run in this app, read the rows, add them up carefully, and show a table: วันที่ | รายละเอียด | บาท, with the total in bold.
