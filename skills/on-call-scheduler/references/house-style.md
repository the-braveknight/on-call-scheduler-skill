# House style for the sheet

`build_xlsx.py` produces this layout, so change rules.json or the script rather than hand-formatting a workbook. Colours, font and column width can be overridden through `style` and each group's `color`/`sub_color` in rules.json.

- One sheet, gridlines off, Arial. Right-to-left for Arabic (`language: "ar"`), left-to-right for English; `rtl` overrides this.
- Row 1: title. Row 2: month. Rows 3-4: grouped headers.
  - Group headers use a dark colour with a light sub-header. Defaults are blue 1F4E79/DDEBF7, then red 8B2E2E/F6DEDE, green, amber.
  - Date and day columns: 3E4C59 with white text.
- Columns: date, day, then each group's columns. A `by_unit` group reads Unit 1 shift A, Unit 1 shift B, Unit 2…; a `by_shift` group puts each shift's slots side by side under one merged sub-header.
- Shift hours sit on their own line in the sub-header. In right-to-left sheets they are wrapped in U+200E marks with no parentheses, so mixed Arabic and English text doesn't get reordered.
- Thin light-grey borders on every cell (C9D1D9). No bold separator lines, no weekend shading. The only row colouring is an alternate-row fill of F7F9FB.
- Someone on two shifts of a `by_unit` group (ward morning + ward night) stays in the same unit for both. The checker treats a split as an error.
- Empty cells get a grey fill (ECEFF3). They appear only for agreed open slots or in a `--soft coverage` diagnosis run.
- No totals section at the bottom unless asked; the checker's table goes in the chat report instead.
- Freeze panes at C5. Page setup: landscape A4, fitted to one page.
- If the layout changed, render a preview and look before sending: `soffice --headless --convert-to pdf rota.xlsx`, or `qlmanage -t -s 1600 -o . rota.xlsx` on a Mac.
