"""Local aggregate quality reports. Only counts, periods and generated text enter the files."""
from datetime import datetime, timezone
from io import BytesIO
from textwrap import wrap


def rates(row):
    remaining = row["pending"] + row["active"]
    if not row["total"]:
        return None, None
    return (remaining + row["approved"]) / row["total"], remaining / row["total"]


def summary(t, pairs):
    before, now = rates(t)
    if before is None:
        return "No records were imported in this range. Rates are unavailable."
    return (f"Across {t['total']:,} records, the failure rate went from {before:.1%} at import to "
            f"{now:.1%} today. Approved fixes: {t['approved']:,}. Awaiting review: {t['pending']:,}. "
            f"Reviews in progress: {t['active']:,}. Matching pairs still open: "
            f"{pairs['pending'] + pairs['uncertain']:,} of {pairs['total']:,}.")


def caption(data):
    return f"{data['scope']} UTC   /   By {data['period']}   /   Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC"


def excel(data):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    overview = book.active
    overview.title = "Executive summary"
    trend = book.create_sheet("Import trends")
    for tab, widths in [(overview, [30, 19, 18, 20]), (trend, [18, 16, 19, 18, 16, 16, 16])]:
        tab.sheet_view.showGridLines = False
        for i, width in enumerate(widths, 1):
            tab.column_dimensions[get_column_letter(i)].width = width
        for n, text in enumerate(["Lab quality   /   " + tab.title, caption(data), data["summary"]], 1):
            tab.merge_cells(start_row=n, end_row=n, start_column=1, end_column=len(widths))
            cell = tab.cell(n, 1, text)
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            tab.row_dimensions[n].height = [30, 30, 66][n - 1]
        tab["A1"].font = Font(size=16, bold=True, color="11445A")
        tab.freeze_panes = "B6"
    t, p = data["totals"], data["pairs"]
    overview.append([])
    overview.append(["Measure", "Count", "At import", "Still invalid"])
    overview.append(["Records", t["total"], *rates(t)])
    for key in ("C6", "D6"):
        overview[key].number_format = "0.0%"
    for name, value in [("Awaiting review", t["pending"]), ("In progress", t["active"]),
                        ("Approved fixes", t["approved"]), ("Matching pairs", p["total"]),
                        ("Awaiting decision", p["pending"]), ("Needs investigation", p["uncertain"]),
                        ("Duplicate", p["duplicate"]), ("Legitimate repeat", p["repeat"])]:
        overview.append([name, value])
    trend.append([])
    trend.append(["UTC period", "Records", "At import", "Still invalid", "Pending", "Active", "Approved"])
    for index, row in enumerate(data["cohorts"], 6):
        trend.append([row["period"], row["total"], *rates(row), row["pending"], row["active"], row["approved"]])
        for cell in (trend.cell(index, 3), trend.cell(index, 4)):
            cell.number_format = "0.0%"
    trend.auto_filter.ref = f"A5:G{trend.max_row}"
    for tab in book:
        for cell in tab[5]:
            cell.fill = PatternFill("solid", fgColor="11445A")
            cell.font = Font(color="FFFFFF", bold=True)
        tab.row_dimensions[5].height = 22
        tab.print_title_rows = "1:5"
        tab.sheet_properties.pageSetUpPr.fitToPage = True
        tab.page_setup.fitToHeight = 0
        tab.page_setup.fitToWidth = 1
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def pdf(data):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen.canvas import Canvas

    out = BytesIO()
    doc = Canvas(out, pagesize=A4)
    doc.setTitle("Lab quality | Executive report")
    navy, teal, amber = "#12354B", "#067970", "#B25519"

    def label(x, y, text, size=10, colour=navy, bold=False):
        doc.setFillColor(colour)
        doc.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        doc.drawString(x, y, str(text))

    rows, pairs = data["cohorts"], data["pairs"]
    pages = max(1, (len(rows) + 13) // 14)
    subtitle = caption(data)
    for page in range(pages):
        label(38, 797, "HEALTHCARE LAB    /    EXECUTIVE REPORT", 10, teal, True)
        label(38, 756, "Data quality", 28, navy, True)
        label(38, 732, subtitle)
        doc.setFillColor("#EBF6F4")
        doc.roundRect(38, 633, 519, 78, 8, fill=1, stroke=0)
        for i, line in enumerate(wrap(data["summary"], 85)):
            label(50, 689 - i * 15, line, 11)
        label(38, 604, "Matching pairs", 13, navy, True)
        label(38, 584, f"Awaiting decision: {pairs['pending']}    /    Needs investigation: {pairs['uncertain']}"
              f"    /    Duplicate: {pairs['duplicate']}    /    Repeat: {pairs['repeat']}")
        label(38, 545, "Failure rates by import period", 15, navy, True)
        for x, name in [(38, "Period"), (116, "Records"), (185, "At import"), (336, "Still invalid"), (487, "Approved")]:
            label(x, 518, name, 10, navy, True)
        for i, row in enumerate(rows[page * 14:(page + 1) * 14]):
            y = 491 - 29 * i
            label(38, y, row["period"])
            label(116, y, row["total"])
            label(487, y, row["approved"])
            for x, fraction, colour in zip((185, 336), rates(row), (amber, teal)):
                doc.setFillColor("#E5EDF1")
                doc.rect(x, y, 85, 8, fill=1, stroke=0)
                doc.setFillColor(colour)
                doc.rect(x, y, 85 * fraction, 8, fill=1, stroke=0)
                label(x + 92, y, f"{fraction:.1%}", 10, colour, True)
        if not rows:
            label(38, 486, "No populated periods.")
        label(38, 78, "Bars use a 0-100% scale. Each period compares the same records at import and at report generation.", 9)
        label(38, 62, "Both records in each pair must fall within the selected range. Only the latest decision counts.", 9)
        label(38, 34, "SYNTHETIC DATA    /    AGGREGATE ONLY", 9, teal, True)
        label(490, 34, f"{page + 1} / {pages}")
        doc.showPage()
    doc.save()
    return out.getvalue()
