# The online ledger: Google Sheets and Drive

Each user has their own ledger in their own Google account. It is one file that every chat reopens and keeps adding to. Two connectors are used:

- **Google Drive** finds the ledger, creates it, and stores bill images.
- **Google Sheets** reads and writes the rows.

Tool names differ between apps. Where tools are loaded on demand, search for them ("google drive create file", "google sheets append") before deciding that they are missing.

## Opening the ledger (every new chat)

1. If a link is already known (`references/ledger-link.md`, memory, preferences or this chat), use it.
2. Otherwise search Drive: `title contains 'เลขาค่าใช้จ่าย' and mimeType = 'application/vnd.google-apps.spreadsheet'` (this connector says `title`, not `name`). Ignore trashed files.
3. Use only a file **owned by this user**. A file with the same name that someone shared with them is another person's ledger: do not read it for totals or write to it, unless the user says it is a shared book and gives its link.
4. One match → check that it has the tabs and headers below, then carry on without mentioning storage. Several → show their links and ask which. None → first use.

## First use: create it for them

Ask one friendly question together with the usual ones about the expense, for example: "ครั้งแรกใช่ไหมคะ ให้สร้างสมุดค่าใช้จ่ายใน Google Drive ของคุณเลยไหมคะ" After a yes:

1. Drive `create_file` with the title `เลขาค่าใช้จ่าย` and `contentMimeType: "application/vnd.google-apps.spreadsheet"`. Search first, always. A second ledger would split the user's totals.
2. With one Sheets batch update: rename the first tab (sheetId 0) to `ส่วนตัว`, add a tab `บริษัท`, freeze row 1, make it bold, and format columns A to I as TEXT except E (number `#,##0.00`). Do this **before** writing data. The connector parses input the way the Sheets screen does, so otherwise dates turn into a local format and 03/12 becomes ambiguous.
3. Write the header in both tabs:
   `ID | วันที่ | รายละเอียด | หมวด | จำนวนเงิน | หลักฐาน | หมายเหตุ | บันทึกเมื่อ | รูปบิล`
4. Write any waiting entries, read them back, and give the link once: "สร้างสมุดให้แล้วค่ะ ต่อไปทุกแชทจะลงเล่มนี้"
5. Save the link to memory if this app has memory. Leave the file private. Never share it for them.

**A connector is missing.** If a connector-suggestion tool exists, show its Connect button; otherwise tell them to connect it in Claude's connector settings. Ask for both in one go.
- Sheets but no Drive: they can create a blank sheet (sheets.new), name it `เลขาค่าใช้จ่าย`, and paste the link. Tell them that without Drive, new chats may ask for the link again and images cannot be stored.
- Neither: keep the entries waiting, as SKILL.md describes.

If an existing sheet holds other data, leave those tabs alone and add ours beside them. If an older ledger has no `รูปบิล` header, add it in I1.

## Recording

The rules in SKILL.md stay the same. Only the writing differs:

- Read the tab first, to choose the next ID and to look for a duplicate (same date and amount → ask).
- ID: `P` or `C` + YYMMDD + `-` + a two-digit running number, for example `P261222-01`.
- Append one row: date as `2026-12-22`, amount as a plain number, evidence as `มี`, `ไม่มี` or `รอส่ง`, then the current time. Put an apostrophe before text that starts with `=`, `+`, `-` or `@`.
- Read the row back before saying it is saved.

## Bill images

Save the row first, so that a failed upload never loses the expense. Then, if the image exists as a file on this machine (chat attachments often do, for example in an uploads folder):

1. Make a small copy. The connector carries the whole file inside the call, so a full-size photo fails:
   `python scripts/expense.py shrink <image> --out <ID>.webp`
   It prints the byte size, then the base64 text.
2. Find or create a private Drive folder named `บิลค่าใช้จ่าย` (`contentMimeType: "application/vnd.google-apps.folder"`), owned by the user. Tell them that storing the picture takes a minute or so.
3. `create_file` in that folder with the title `<ID> <รายละเอียด>.webp`, type `image/webp`, and the base64 content copied exactly.
4. Check the file: its size in `get_file_metadata` must equal the printed byte size. If you can, download it and compare it too. If it differs, the copy is damaged: trash that file, which you just made, and use the fallback.
5. Put the file's link in column I and set evidence to `มี`.

Be honest that this is a reduced, readable copy and not the original. For a bill needed for tax or reimbursement, suggest that they keep the original as well.

**Fallback** when there is no image file, or the upload fails: note the shop and reference number in หมายเหตุ, and tell the user that the picture is not stored. They can put the original in the `บิลค่าใช้จ่าย` folder with the Drive app. When they say it is there, search the folder, confirm which file it is, and write its link in column I.

**"ขอดูบิล…"** → find the row and give the link in column I. Images already in Drive open there at the size they were stored.

## Editing and deleting

Edit the same file. Never create a new one to make a change. Ask for the same two confirmations as in SKILL.md; no script stops you here, so take care. Read the row again right before changing it, because row numbers move. To delete, move the row to a tab named `ถังขยะ` (create it if needed): write it there, check that it arrived, then remove it from the original tab. That keeps it recoverable. Leave the bill image where it is.

## Summaries, cards and exports

Read `A:H` of each tab needed and save the values as they are to a temporary JSON file:

```json
{"personal": [["P261222-01", "2026-12-22", "ค่าข้าว", "อาหาร", 500, "ไม่มี", ""]], "company": []}
```

Then add `--rows that-file.json` to `summary`, `card` or `export`. The other options are the same. Let the script do the adding up.

If the script cannot run in this app, read the rows, add them up carefully, and show a table: วันที่ | รายละเอียด | บาท, with the total in bold.
