"""Render only frozen aggregate values. No access to operational tables."""
from io import BytesIO

NAMES = ("completion", "retention", "followup")
LABELS = ("Treatment completion", "Treatment retention", "Follow-up attendance")


def indicators(data):
    count = data["valid"] + data["invalid"]
    return [("Lab validation", data["valid"], count)] + [
        (title, data["total"][key]["n"], data["total"][key]["d"])
        for key, title in zip(NAMES, LABELS)]


def excel(report):
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    data = report.snapshot
    book = Workbook()
    book.remove(book.active)

    def sheet(name, headers):
        tab = book.create_sheet(name)
        tab.sheet_view.showGridLines = False
        tab.freeze_panes = "B5"
        tab.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        tab.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(headers))
        tab["A1"] = f"Healthcare Lab    /    {name}    /    #{report.id}"
        tab["A2"] = f"{report.period}    {report.start} to {report.end} UTC    /    Synthetic data"
        tab.row_dimensions[1].height = 26
        tab.row_dimensions[2].height = 19
        tab["A1"].font = Font(size=15, bold=True, color="15364C")
        tab["A2"].font = Font(size=11, color="076D68")
        for col, title in enumerate(headers, 1):
            tab.column_dimensions[get_column_letter(col)].width = 30 if col == 1 else max(18, len(title) + 5)
            cell = tab.cell(4, col, title)
            cell.fill = PatternFill("solid", fgColor="15364C")
            cell.font = Font(color="FFFFFF", bold=True)
        tab.row_dimensions[4].height = 21
        return tab

    summary = sheet("Summary", ["Indicator", "Numerator", "Denominator", "Rate"])
    groups = sheet("Registry", ["Category", "Cases", "Started", "Completed", "Retained",
                                "Visits due", "Attended", "Completion", "Retention", "Attendance"])
    lab = sheet("Laboratory", ["Validation outcome", "Records", "Share", "Date basis"])
    for i, (label, n, d) in enumerate(indicators(data), 5):
        summary.append([label, n, d, f'=IF(C{i}=0,"n.a.",B{i}/C{i})'])
        summary[f"D{i}"].number_format = "0.00%"
    for i, (name, g) in enumerate(data["groups"].items(), 5):
        groups.append([name, g["cases"], g["completion"]["d"], g["completion"]["n"],
                       g["retention"]["n"], g["followup"]["d"], g["followup"]["n"],
                       *[f'=IF({d}{i}=0,"n.a.",{n}{i}/{d}{i})' for n, d in ("DC", "EC", "GF")]])
        for col in "HIJ":
            groups[f"{col}{i}"].number_format = "0.00%"
    groups.auto_filter.ref = groups.dimensions.replace("A1:", "A4:")
    for i, key in enumerate(("valid", "invalid"), 5):
        lab.append([key.title(), data[key], f'=IF(SUM(B$5:B$6)=0,"n.a.",B{i}/SUM(B$5:B$6))', "Import date"])
        lab[f"C{i}"].number_format = "0.00%"
    for tab in book:
        for row in tab.iter_rows(min_row=5):
            tab.row_dimensions[row[0].row].height = 18
            if row[0].row % 2:
                for cell in row:
                    cell.fill = PatternFill("solid", fgColor="EAF4F4")
    summary["A10"] = "Cases diagnosed"
    summary["B10"] = data["total"]["cases"]
    summary.merge_cells("A11:D11")
    summary["A11"] = "Registry outcomes through period end. No eligible observations = n.a."
    chart = BarChart()
    chart.title = "Cases by category"
    chart.type = "bar"
    chart.add_data(Reference(groups, min_col=2, min_row=4, max_row=15), titles_from_data=True)
    chart.set_categories(Reference(groups, min_col=1, min_row=5, max_row=15))
    chart.legend = None
    chart.series[0].graphicalProperties.solidFill = "08776B"
    chart.width, chart.height = 16, 9
    summary.add_chart(chart, "A13")
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def pdf(report):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen.canvas import Canvas
    stream = BytesIO()
    c = Canvas(stream, pagesize=A4)
    c.setTitle(f"Healthcare Lab report {report.id}")
    data = report.snapshot
    navy, teal, muted = "#15364C", "#08776B", "#466275"

    def text(x, y, message, size=10, colour=navy, bold=False, right=False):
        c.setFillColor(colour)
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        (c.drawRightString if right else c.drawString)(x, y, str(message))

    def box(x, y, w, h, colour):
        c.setFillColor(colour)
        c.rect(x, y, w, h, fill=1, stroke=0)

    box(0, 713, 596, 130, navy)
    text(38, 803, "HEALTHCARE LAB    /    SYNTHETIC DATA", 10, "#91DFD0", True)
    text(557, 803, f"REPORT  {report.id}", 10, "white", True, True)
    text(38, 764, report.period + " performance report", 24, "white", True)
    text(38, 735, f"{report.start}  to  {report.end}    /    UTC", 12, "white")
    total = data["valid"] + data["invalid"]
    cases = data["total"]["cases"]
    lab_label = "lab record" if total == 1 else "lab records"
    case_label = "registry case" if cases == 1 else "registry cases"
    text(38, 677, f"{total:,} {lab_label}     /     {cases:,} {case_label}", 15, navy, True)
    for i, (title, n, d) in enumerate(indicators(data)):
        y = 635 - 36 * i
        text(38, y, title, 11, navy, True)
        box(183, y, 200, 8, "#E1EDEF")
        if d:
            box(183, y, 200 * n / d, 8, teal)
        text(481, y, f"{n:,} / {d:,}", 10, muted, right=True)
        text(557, y, f"{100*n/d:.2f}%" if d else "n.a.", 11, teal, True, True)
    text(38, 482, "Registry by diagnosis category", 14, navy, True)
    columns = [48, 211, 328, 435, 548]
    box(38, 437, 519, 26, navy)
    for j, label in enumerate(("Category", "Cases", "Completion", "Retention", "Attendance")):
        text(columns[j], 446, label, 10, "white", True, j > 0)
    for i, (label, group) in enumerate(data["groups"].items()):
        y = 418 - 23 * i
        if i % 2 == 0:
            box(38, y-6, 519, 23, "#EFF6F7")
        text(48, y, label)
        text(211, y, group["cases"], right=True)
        for col, key in zip(columns[2:], NAMES):
            value = group[key]["percent"]
            text(col, y, "n.a." if value is None else f"{value:.2f}%", right=True)
    for i, note in enumerate((
        "Lab validation uses import dates and the status saved when the report was generated.",
        "Registry cases use diagnosis dates and events through period end. Completion and retention",
        "use started courses. Retention includes active and completed courses. Attendance uses visits due.",
        "n.a. means no eligible records. These demonstration measures have no clinical interpretation.",
    )):
        text(38, 142 - i * 15, note, 9.5, muted)
    box(38, 67, 519, 1, "#BED3D8")
    text(38, 46, "Generated " + report.created_at.strftime("%Y-%m-%d %H:%M UTC"), 9, muted)
    text(557, 46, "1 / 1", 9, muted, right=True)
    c.showPage()
    c.save()
    return stream.getvalue()
