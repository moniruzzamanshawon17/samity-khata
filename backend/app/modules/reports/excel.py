"""Small helpers for writing .xlsx files with openpyxl."""

from collections.abc import Iterable, Sequence
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TAKA_FORMAT = '#,##0.00 "৳"'
HEADER_FILL = PatternFill("solid", fgColor="E6F2EC")


def taka(paisa: int) -> float:
    return paisa / 100


def add_sheet(
    wb: Workbook,
    title: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
    *,
    money_columns: Sequence[int] = (),
    first: bool = False,
) -> Worksheet:
    """A sheet with a bold, frozen header row, money columns in taka and
    column widths that fit the content."""
    ws: Worksheet = wb.active if first and wb.active is not None else wb.create_sheet()
    ws.title = title[:31]
    ws.append(list(headers))
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = HEADER_FILL
    for row in rows:
        ws.append(list(row))
    for col in money_columns:
        for (cell,) in ws.iter_rows(min_row=2, min_col=col, max_col=col):
            cell.number_format = TAKA_FORMAT
    for idx, column in enumerate(ws.columns, start=1):
        width = max(len(str(c.value)) if c.value is not None else 0 for c in column)
        ws.column_dimensions[get_column_letter(idx)].width = min(max(width + 2, 10), 50)
    ws.freeze_panes = "A2"
    return ws


def to_bytes(wb: Workbook) -> bytes:
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
