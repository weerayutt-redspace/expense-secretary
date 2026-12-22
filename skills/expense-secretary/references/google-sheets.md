# The online ledger: Google Sheets and Drive

Each user has their own ledger in their own Google account. It is one file that every chat reopens and keeps adding to. Two connectors are used:

- **Google Drive** finds the ledger, creates it, and stores bill images.
- **Google Sheets** reads and writes the rows.

Tool names differ between apps. Where tools are loaded on demand, search for them ("google drive create file", "google sheets append") before deciding that they are missing.

## Opening the ledger (every new chat)

1. If a link is already known (`references/ledger-link.md`, memory, preferences or this chat), use it.
2. Otherwise search Drive: `title contains 'เลขาค่าใช้จ่าย' and mimeType = 'application/vnd.google-apps.spreadsheet'` (this connector says `title`, not `name`). Ignore trashed files.
3. Use only a file **owned by this user**. A file with the same name that someone shared with them is another person's ledger: do not read it for totals or write to it, unless the user says it is a shared book and gives its link.
4. One match → check that it has the tabs and headers below, then carry on without mentioning storage. Several → show their links and ask which. None → "Creating the ledger".

## Connecting for the first time

Only the user can approve access to their Google account, so make that the only thing they have to do:

1. If a connector-suggestion tool exists, use it to show the Connect buttons for **Google Drive** and **Google Sheets** together. Otherwise point them to Connectors in Claude's settings. A connector that is connected but switched off in this chat is turned on from the + menu.
2. Send one short message with it, for example:
   > สวัสดีค่ะ ครั้งแรกขอเชื่อม Google ก่อนนะคะ จะได้เก็บให้ถาวร ข้อมูลอยู่ใน Google ของคุณเอง
   > 1. กดเชื่อม **Google Drive**
   > 2. กดเชื่อม **Google Sheets** (ใช้บัญชี Google เดียวกัน)
   > เสร็จแล้วพิมพ์ "ต่อ" ได้เลยค่ะ ที่เหลือจัดการให้เอง ✨
   > ค่าข้าว 500 บาท จำไว้ให้ในแชทนี้แล้ว แต่ยังไม่ได้บันทึกนะคะ
3. When they come back, look for the tools again. Then open or create the ledger, and carry on with the waiting expense and its remaining questions. They should not have to type the expense again.
4. Still missing → a new chat may be needed before the tools show up. Say so, and give them the entry as one line to paste there.

**Sheets says "not found" for a file that Drive can see.** The two connectors are signed in to different Google accounts. This is common when Sheets was connected long ago, and reconnecting often picks the old account again without asking. Do not create another ledger. Get the owner's address from the Drive result and give these steps, which are known to work:
> สมุดอยู่ในบัญชี <อีเมลเจ้าของ> แต่ Google Sheets เชื่อมไว้กับอีกบัญชีค่ะ แก้ครั้งเดียวจบ
> 1. เปิด claude.ai ในหน้าต่างไม่ระบุตัวตน (Incognito) แล้วล็อกอินบัญชี Claude เดิม
> 2. Settings → Connectors → Google Sheets กด Disconnect ก่อน แล้วค่อย Connect
> 3. ล็อกอิน Google ด้วย <อีเมลเจ้าของ> และติ๊กสิทธิ์ให้ครบ
> เสร็จแล้วพิมพ์ "ต่อ" ค่ะ

Sheets connected but Drive refused: they can create a blank sheet (sheets.new), name it `เลขาค่าใช้จ่าย`, and paste the link. Tell them that without Drive, new chats may ask for the link again and images cannot be stored.

## Creating the ledger

A second ledger would split the user's totals, and Drive search can lag behind a file made a few minutes ago. So before creating, also look through the recent files list for the same name. If the user or your memory says they have used this before, ask for the link instead of creating.

1. Drive `create_file` with the title `เลขาค่าใช้จ่าย` and `contentMimeType: "application/vnd.google-apps.spreadsheet"`.
2. With one Sheets batch update: rename the first tab (sheetId 0) to `ส่วนตัว`, add a tab `บริษัท`, freeze row 1, make it bold, and format columns A to I as TEXT except E (number `#,##0.00`). Do this **before** writing data. The connector parses input the way the Sheets screen does, so otherwise dates turn into a local format and 03/12 becomes ambiguous.
3. Write the header in both tabs:
   `ID | วันที่ | รายละเอียด | หมวด | จำนวนเงิน | หลักฐาน | หมายเหตุ | บันทึกเมื่อ | รูปบิล`
4. Write any waiting entries, read them back, and give the link once: "สร้างสมุดให้แล้วค่ะ ต่อไปทุกแชทจะลงเล่มนี้"
5. Save the link to memory if this app has memory. Leave the file private. Never share it for them.

If Sheets fails after the file was created, finish that same file on the next try rather than making another. If an existing sheet holds other data, leave those tabs alone and add ours beside them. If an older ledger has no `รูปบิล` header, add it in I1.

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
