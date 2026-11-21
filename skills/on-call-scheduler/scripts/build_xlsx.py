#!/usr/bin/env python3
"""Write a schedule to Excel in the approved house style.

  python build_xlsx.py rules.json schedule.json out.xlsx
  python build_xlsx.py rules.json schedule.json out.xlsx --onto their_copy.xlsx

Without --onto the sheet is built from scratch (layout in
references/house-style.md). With --onto, the given workbook (for example one the
user edited and sent back) is copied and only the cells whose name differs are
rewritten, so its own formatting survives. Prints the changed cells.
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from schedule_io import FIRST_DATA_ROW, LRM, Config, load_schedule, norm_name

STYLE = {
    "font": "Arial",
    "date_header": "3E4C59",
    "border": "C9D1D9",
    "alt_row": "F7F9FB",
    "empty": "ECEFF3",  # open slots, or slots a --soft coverage run left unfilled
    "title_size": 16,
    "column_width": 15,
}  # rules.json "style" overrides any of these
DEFAULT_GROUP_COLORS = [("1F4E79", "DDEBF7"), ("8B2E2E", "F6DEDE"), ("385723", "E2EFDA"), ("7F6000", "FFF2CC")]


def fill(hex_):
    return PatternFill("solid", start_color=hex_, end_color=hex_)


def build(cfg: Config, sched: dict, out: str):
    STYLE.update(cfg.data.get("style", {}))
    wb = Workbook()
    ws = wb.active
    ws.title = cfg.data.get("sheet_name", cfg.lang["sheet"])
    ws.sheet_view.rightToLeft = cfg.rtl
    ws.sheet_view.showGridLines = False
    cols = cfg.columns()
    ncol = 2 + len(cols)
    side = Side(style="thin", color=STYLE["border"])
    border = Border(left=side, right=side, top=side, bottom=side)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    F = lambda **kw: Font(name=STYLE["font"], **kw)

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncol)
    ws.cell(1, 1, cfg.data.get("title", cfg.lang["title"])).font = F(bold=True, size=STYLE["title_size"])
    ws.cell(1, 1).alignment = center
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncol)
    ws.cell(2, 1, cfg.month_label()).font = F(bold=True, size=12)
    ws.cell(2, 1).alignment = center
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 20

    for c, label in ((1, cfg.data.get("date_label", cfg.lang["date"])),
                     (2, cfg.data.get("day_label", cfg.lang["day"]))):
        ws.merge_cells(start_row=3, start_column=c, end_row=4, end_column=c)
        for r in (3, 4):
            ws.cell(r, c).fill = fill(STYLE["date_header"])
            ws.cell(r, c).border = border
        ws.cell(3, c, label).font = F(bold=True, color="FFFFFF")
        ws.cell(3, c).alignment = center

    # group header (row 3) and sub-headers (row 4)
    for gi, g in enumerate(cfg.groups):
        span = [k for k, col in enumerate(cols) if col["group"] == g["id"]]
        if not span:
            continue
        dark, light = DEFAULT_GROUP_COLORS[gi % len(DEFAULT_GROUP_COLORS)]
        dark, light = g.get("color", dark), g.get("sub_color", light)
        c0, c1 = 3 + span[0], 3 + span[-1]
        if c1 > c0:
            ws.merge_cells(start_row=3, start_column=c0, end_row=3, end_column=c1)
        ws.cell(3, c0, g["label"]).font = F(bold=True, color="FFFFFF", size=12)
        for c in range(c0, c1 + 1):
            ws.cell(3, c).fill = fill(dark)
            ws.cell(3, c).border = border
            ws.cell(3, c).alignment = center
        k = 0
        while k < len(span):
            col = cols[span[k]]
            run = 1
            while (k + run < len(span) and g.get("layout") != "by_unit"
                   and cols[span[k + run]]["code"] == col["code"]):
                run += 1
            c = 3 + span[k]
            hours = cfg.shifts[col["code"]].get("hours", "")
            ws.cell(4, c, f"{col['sub']}\n{LRM}{hours}{LRM}" if hours and cfg.rtl
                    else f"{col['sub']}\n{hours}" if hours else col["sub"])
            if run > 1:
                ws.merge_cells(start_row=4, start_column=c, end_row=4, end_column=c + run - 1)
            for cc in range(c, c + run):
                ws.cell(4, cc).fill = fill(light)
                ws.cell(4, cc).border = border
                ws.cell(4, cc).alignment = center
                ws.cell(4, cc).font = F(bold=True, size=10)
            k += run
    ws.row_dimensions[3].height = 22
    ws.row_dimensions[4].height = 36

    for t in cfg.all_days:
        r = FIRST_DATA_ROW + t - 1
        day = sched["days"].get(str(t), {})
        row_fill = fill(STYLE["alt_row"]) if t % 2 == 0 else None
        d = ws.cell(r, 1, dt.datetime(cfg.year, cfg.month, t))
        d.number_format = "d/m"
        ws.cell(r, 2, cfg.weekday_label(t))
        counters = {}
        for k, col in enumerate(cols):
            i = counters.get(col["code"], 0)
            counters[col["code"]] = i + 1
            cells = day.get(col["code"], [])
            name = cells[i] if i < len(cells) else None
            cell = ws.cell(r, 3 + k, name)
            if name is None:
                cell.fill = fill(STYLE["empty"])
            elif row_fill:
                cell.fill = row_fill
        for c in range(1, ncol + 1):
            cell = ws.cell(r, c)
            cell.border = border
            cell.alignment = center
            cell.font = F(size=10, bold=c <= 2)
            if c <= 2 and row_fill:
                cell.fill = row_fill
        ws.row_dimensions[r].height = 20

    ws.column_dimensions["A"].width = 8
    ws.column_dimensions["B"].width = 10 if cfg.rtl else 12
    for k in range(len(cols)):
        ws.column_dimensions[get_column_letter(3 + k)].width = STYLE["column_width"]
    ws.freeze_panes = "C5"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.3
    ws.page_margins.top = ws.page_margins.bottom = 0.4
    wb.save(out)


def onto(cfg: Config, sched: dict, base: str, out: str):
    """Rewrite only the cells that differ, keeping the workbook's own styling."""
    if base != out:
        shutil.copyfile(base, out)
    current, info = load_schedule(out, cfg)
    wb = load_workbook(out)
    ws = wb.worksheets[0]
    changes = []
    for (t, code, i), coord in info["cells"].items():
        old = current["days"][str(t)][code][i]
        new_list = sched["days"].get(str(t), {}).get(code, [])
        new = new_list[i] if i < len(new_list) else old
        if norm_name(old) == norm_name(new) or (old is None and new is None):
            continue
        cell = ws[coord]
        cell.value = new
        if new is None:
            cell.fill = fill(STYLE["empty"])
        elif old is None:
            cell.fill = PatternFill(fill_type=None)
        changes.append((t, code, i, coord, old, new))
    wb.save(out)
    return changes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rules")
    ap.add_argument("schedule", help="schedule .json (from solve.py) or .xlsx")
    ap.add_argument("out")
    ap.add_argument("--onto", help="existing workbook to edit in place of building a new one")
    args = ap.parse_args()
    cfg = Config.load(args.rules)
    sched, _ = load_schedule(args.schedule, cfg)
    if args.onto:
        changes = onto(cfg, sched, args.onto, args.out)
        print(f"wrote {args.out}: {len(changes)} cell(s) changed")
        for t, code, i, coord, old, new in changes:
            print(f"  day {t} {code}#{i + 1} ({coord}): {old or '(empty)'} -> {new or '(empty)'}")
    else:
        build(cfg, sched, args.out)
        print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
