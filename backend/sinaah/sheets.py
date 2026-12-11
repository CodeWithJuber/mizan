"""A workbook spec rendered as ``.xlsx`` with openpyxl (docs/files.md).

Numbers are written exactly as given; text is written as text whatever its first
character (``=``, ``+``, ``-`` or ``@`` included, with the quote prefix so it stays
text when edited); formulas are MIZAN's own spelling of the allow-listed trees
(``formulas.render``); charts are native charts over the sheet's own cells. The
file holds no macro, external link, connection or DDE: openpyxl writes none, and
nothing the spec says can ask for one.
"""

from __future__ import annotations

import io

from . import formulas
from .slides import CHART, LINE, QUIET, TEXT, rtl
from .spec import Formula, Sheet, SheetChart, Workbook

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Languages written right to left (primary subtags).
RTL_LANGUAGES = frozenset({"ar", "arc", "ckb", "dv", "fa", "he", "ps", "sd", "ug", "ur", "yi"})
# Characters a spreadsheet would read as the start of a formula in typed text.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def right_to_left(book: Workbook) -> bool:
    return book.lang.split("-")[0] in RTL_LANGUAGES or rtl(book.title)


def xlsx(book: Workbook) -> bytes:
    from openpyxl import Workbook as Excel

    excel = Excel()
    excel.remove(excel.active)
    excel.properties.title = book.title
    excel.properties.creator = "MIZAN"
    excel.properties.language = book.lang
    excel.calculation.fullCalcOnLoad = True  # opened, the formulas are computed
    backwards = right_to_left(book)
    for sheet in book.sheets:
        _sheet(excel.create_sheet(sheet.name), sheet, backwards)
    out = io.BytesIO()
    excel.save(out)
    return out.getvalue()


def _text(cell, value: str) -> None:
    cell.value = value
    cell.data_type = "s"
    if value.startswith(_FORMULA_START):
        cell.quotePrefix = True


def _sheet(worksheet, sheet: Sheet, backwards: bool) -> None:
    from openpyxl.styles import Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    worksheet.sheet_view.rightToLeft = backwards
    worksheet.freeze_panes = "A2"
    heading = Font(bold=True, color=TEXT)
    fill = PatternFill("solid", fgColor=QUIET)
    rule = Border(bottom=Side(style="thin", color=LINE))
    widths = [len(name) for name in sheet.columns]
    for column, name in enumerate(sheet.columns, start=1):
        cell = worksheet.cell(row=1, column=column)
        _text(cell, name)
        cell.font, cell.fill, cell.border = heading, fill, rule
    for row, values in enumerate(sheet.rows, start=2):
        for column, value in enumerate(values, start=1):
            if value is None:
                continue
            cell = worksheet.cell(row=row, column=column)
            if isinstance(value, Formula):
                cell.value = formulas.render(value.tree)
            elif isinstance(value, str):
                _text(cell, value)
                widths[column - 1] = max(widths[column - 1], len(value))
            else:
                cell.value = value
                widths[column - 1] = max(widths[column - 1], len(str(value)))
    for column, width in enumerate(widths, start=1):
        worksheet.column_dimensions[get_column_letter(column)].width = min(max(width, 6) + 2, 60)
    if sheet.chart is not None:
        _chart(worksheet, sheet, sheet.chart)


def _chart(worksheet, sheet: Sheet, chart: SheetChart) -> None:
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference

    last = 1 + min(chart.rows or len(sheet.rows), len(sheet.rows))
    if last < 2:
        return  # no rows to chart
    made: BarChart | LineChart | PieChart
    if chart.kind in ("bar", "column"):
        made = BarChart()
        made.type = "bar" if chart.kind == "bar" else "col"
    elif chart.kind == "line":
        made = LineChart()
    else:
        made = PieChart()
    made.title = chart.title or None
    made.style = 2
    for name in chart.series:
        column = sheet.columns.index(name) + 1
        made.add_data(
            Reference(worksheet, min_col=column, min_row=1, max_row=last), titles_from_data=True
        )
    categories = sheet.columns.index(chart.categories) + 1
    made.set_categories(Reference(worksheet, min_col=categories, min_row=2, max_row=last))
    for index, series in enumerate(made.series):
        colour = CHART[index % len(CHART)]
        series.graphicalProperties.solidFill = colour
        series.graphicalProperties.line.solidFill = colour
    made.width, made.height = 18, 9
    anchor = f"{_letter(len(sheet.columns) + 2)}2"
    worksheet.add_chart(made, anchor)


def _letter(column: int) -> str:
    return formulas.column_letters(min(column, formulas.MAX_COLUMN))
