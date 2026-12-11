"""Report renderers: Excel (openpyxl), CSV (stdlib), PDF (reportlab platypus).

All renderers consume the plain dicts from services/data.py — no DB access here.
Generated timestamp + limitations are included in every format.
"""
import csv
import io
from datetime import datetime, timezone

API_HEADERS = ["endpoint", "module", "requests", "errors", "error_rate_pct", "timeouts",
               "avg_ms", "p50_ms", "p90_ms", "p95_ms", "p99_ms", "min_ms", "max_ms"]
USER_HEADERS = ["employee_code", "login_ok", "login_error_kind", "requests", "errors"]


def _now_text():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _summary_lines(data):
    if data["kind"] == "comparison":
        lines = []
        for s in data["summaries"]:
            lines.append(
                f"Execution {s['execution_id'][:8]} | {s['configuration']} | {s['environment']} | "
                f"scenario={s['scenario']} | planned={s['planned_users']} spawned={s['spawned_users']} "
                f"auth={s['authenticated_users']} login_fail={s['login_failures']} | "
                f"requests={s['total_requests']} errors={s['total_errors']} (${s['error_rate_pct']}%)")
        return lines
    s = data["summary"]
    return [
        f"Configuration: {s['configuration']}",
        f"Environment: {s['environment']} ({s['environment_type']}) {s['base_url']}",
        f"Scenario: {s['scenario']} [{s['execution_type']}]",
        f"Planned/spawned/authenticated VU: {s['planned_users']}/{s['spawned_users']}/{s['authenticated_users']}",
        f"Login success/failures: {s['login_success']}/{s['login_failures']}",
        f"Requests/errors: {s['total_requests']}/{s['total_errors']} ({s['error_rate_pct']}%)",
        f"Duration: {s['duration_seconds']}s | RPS: {s['rps']}",
        f"Started: {s['started_at']} | Finished: {s['finished_at']}",
        f"Spawn rate: {s['spawn_rate']}/s | Think time: {s['think_time']} | Timeout: {s['timeout_seconds']}s",
        f"User groups: {', '.join(s['user_groups']) or '-'}",
    ]


# ---------------------------------------------------------------- Excel
def render_xlsx(data, title):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    header_fill = PatternFill("solid", fgColor="1B6AC9")
    header_font = Font(color="FFFFFF", bold=True)
    title_font = Font(bold=True, size=13)
    section_font = Font(bold=True, size=11)

    def write_table(ws, start_row, headers, rows):
        for col, header in enumerate(headers, start=1):
            cell = ws.cell(row=start_row, column=col, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", wrap_text=True)
        for r_offset, row in enumerate(rows, start=1):
            for col, value in enumerate(row, start=1):
                ws.cell(row=start_row + r_offset, column=col,
                        value="" if value is None else value)
        return start_row + 1 + len(rows) + 1  # blank separator row

    def autofit(ws, widths):
        for i, width in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = width

    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = title
    ws["A1"].font = title_font
    ws["A2"] = f"Generated: {_now_text()}"
    row = 4
    ws.cell(row=row, column=1, value="Configuration & headline metrics").font = section_font
    row += 1
    if data["kind"] == "comparison":
        headers = ["execution", "configuration", "environment", "scenario", "planned", "spawned",
                   "authenticated", "login_failures", "requests", "errors", "error_rate_pct", "rps"]
        rows = [[s["execution_id"][:8], s["configuration"], s["environment"], s["scenario"],
                 s["planned_users"], s["spawned_users"], s["authenticated_users"], s["login_failures"],
                 s["total_requests"], s["total_errors"], s["error_rate_pct"], s["rps"]]
                for s in data["summaries"]]
        row = write_table(ws, row, headers, rows)
        ws.cell(row=row, column=1, value="Deltas vs baseline (first execution)").font = section_font
        row += 1
        row = write_table(ws, row, ["execution", "metric", "baseline", "value", "delta_pct"],
                          [[d["execution"], d["metric"], d["baseline"], d["value"], d["delta_pct"]]
                           for d in data["deltas"]])
        ws.cell(row=row, column=1, value="Endpoint P95 deltas (common endpoints)").font = section_font
        row += 1
        write_table(ws, row, ["endpoint", "baseline_p95_ms", "execution", "p95_ms", "delta_pct"],
                    [[d["endpoint"], d["baseline_p95_ms"], d["execution"], d["p95_ms"], d["delta_pct"]]
                     for d in data["endpoint_deltas"]])
        autofit(ws, [14, 26, 18, 22, 12, 12, 12, 12, 12, 12, 14, 10])
    else:
        for line in _summary_lines(data):
            ws.cell(row=row, column=1, value=line)
            row += 1
        ws.merge_cells(start_row=4, start_column=1, end_row=4, end_column=2)
        autofit(ws, [110, 30])
        ws2 = wb.create_sheet("API-wise")
        ws2["A1"] = f"{title} — API-wise (measured)"
        ws2["A1"].font = title_font
        write_table(ws2, 3, API_HEADERS,
                    [[r[h] for h in API_HEADERS] for r in data["api_rows"]])
        autofit(ws2, [52, 14, 10, 10, 13, 10, 10, 10, 10, 10, 10, 10, 10])
        ws3 = wb.create_sheet("User-wise")
        ws3["A1"] = f"{title} — User-wise (each VU authenticated individually)"
        ws3["A1"].font = title_font
        write_table(ws3, 3, USER_HEADERS,
                    [[r[h] for h in USER_HEADERS] for r in data["user_rows"]])
        autofit(ws3, [18, 12, 18, 12, 12])
        ws4 = wb.create_sheet("Module-wise")
        write_table(ws4, 1, ["module", "requests", "errors", "error_rate_pct", "timeouts", "avg_ms"],
                    [[r["module"], r["requests"], r["errors"], r["error_rate_pct"], r["timeouts"], r["avg_ms"]]
                     for r in data["module_rows"]])
        autofit(ws4, [22, 12, 12, 14, 12, 12])
        ws5 = wb.create_sheet("Issues & Notes")
        r5 = 1
        ws5.cell(row=r5, column=1, value="Bottleneck issues (evidence = measured; possible cause = hypothesis)").font = section_font
        r5 += 1
        r5 = write_table(ws5, r5, ["severity", "rule", "title", "endpoint", "possible_cause", "recommendation"],
                         [[i["severity"], i["rule"], i["title"], i["endpoint"], i["possible_cause"], i["recommendation"]]
                          for i in data["issues"]])
        ws5.cell(row=r5, column=1, value="Limitations").font = section_font
        r5 += 1
        for note in data["limitations"]:
            ws5.cell(row=r5, column=1, value=f"- {note}")
            r5 += 1
        autofit(ws5, [12, 22, 44, 40, 50, 50])
        for sheet in (ws2, ws3, ws4, ws5):
            sheet.freeze_panes = "A4" if sheet.title in ("API-wise", "User-wise") else "A1"
    ws_notes = wb.create_sheet("Notes")
    ws_notes["A1"] = "Limitations & method"
    ws_notes["A1"].font = title_font
    for i, note in enumerate(data["limitations"], start=2):
        ws_notes.cell(row=i, column=1, value=f"- {note}")
    ws_notes.column_dimensions["A"].width = 130

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------- CSV
def render_csv(data, title):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([title])
    writer.writerow([f"Generated: {_now_text()}"])
    writer.writerow([])
    if data["kind"] == "comparison":
        writer.writerow(["section", "execution", "configuration", "environment", "scenario",
                         "planned", "spawned", "authenticated", "login_failures", "requests",
                         "errors", "error_rate_pct", "rps"])
        for s in data["summaries"]:
            writer.writerow(["summary", s["execution_id"][:8], s["configuration"], s["environment"],
                             s["scenario"], s["planned_users"], s["spawned_users"], s["authenticated_users"],
                             s["login_failures"], s["total_requests"], s["total_errors"],
                             s["error_rate_pct"], s["rps"]])
        writer.writerow([])
        writer.writerow(["section", "execution", "metric", "baseline", "value", "delta_pct"])
        for d in data["deltas"]:
            writer.writerow(["delta", d["execution"], d["metric"], d["baseline"], d["value"], d["delta_pct"]])
        writer.writerow([])
        writer.writerow(["section", "endpoint", "baseline_p95_ms", "execution", "p95_ms", "delta_pct"])
        for d in data["endpoint_deltas"]:
            writer.writerow(["endpoint_delta", d["endpoint"], d["baseline_p95_ms"], d["execution"],
                             d["p95_ms"], d["delta_pct"]])
    else:
        for line in _summary_lines(data):
            writer.writerow([line])
        writer.writerow([])
        writer.writerow(["section"] + API_HEADERS)
        for row in data["api_rows"]:
            writer.writerow(["api"] + [row[h] for h in API_HEADERS])
        writer.writerow([])
        writer.writerow(["section"] + USER_HEADERS)
        for row in data["user_rows"]:
            writer.writerow(["user"] + [row[h] for h in USER_HEADERS])
        writer.writerow([])
        writer.writerow(["section", "module", "requests", "errors", "error_rate_pct", "timeouts", "avg_ms"])
        for row in data["module_rows"]:
            writer.writerow(["module", row["module"], row["requests"], row["errors"],
                             row["error_rate_pct"], row["timeouts"], row["avg_ms"]])
        writer.writerow([])
        writer.writerow(["section", "severity", "rule", "title", "endpoint", "possible_cause", "recommendation"])
        for issue in data["issues"]:
            writer.writerow(["issue", issue["severity"], issue["rule"], issue["title"], issue["endpoint"],
                             issue["possible_cause"], issue["recommendation"]])
    writer.writerow([])
    writer.writerow(["Limitations"])
    for note in data["limitations"]:
        writer.writerow([f"- {note}"])
    return output.getvalue().encode("utf-8")


# ---------------------------------------------------------------- PDF
def render_pdf(data, title):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    buffer = io.BytesIO()
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4),
                            leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm,
                            title=title)
    story = []
    story.append(Paragraph(title, styles["Title"]))
    story.append(Paragraph(f"Generated {_now_text()} · Odoo Performance Platform", styles["Normal"]))
    story.append(Spacer(1, 4 * mm))

    def styled_table(headers, rows, widths=None):
        table_data = [[Paragraph(f"<b>{h}</b>", styles["Normal"]) for h in headers]]
        for row in rows:
            table_data.append([Paragraph(str(v) if v is not None else "—", styles["Normal"]) for v in row])
        table = Table(table_data, repeatRows=1, colWidths=widths)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B6AC9")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B9C9DA")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EFF4FA")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        return table

    story.append(Paragraph("Configuration & headline metrics", styles["Heading2"]))
    for line in _summary_lines(data):
        story.append(Paragraph(f"• {line}", styles["Normal"]))
    story.append(Spacer(1, 4 * mm))

    if data["kind"] == "comparison":
        story.append(Paragraph("Comparison summary", styles["Heading2"]))
        story.append(styled_table(
            ["Execution", "Planned", "Spawned", "Auth", "Login fail", "Requests", "Errors", "Err%", "RPS"],
            [[s["execution_id"][:8], s["planned_users"], s["spawned_users"], s["authenticated_users"],
              s["login_failures"], s["total_requests"], s["total_errors"], s["error_rate_pct"], s["rps"]]
             for s in data["summaries"]]))
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph("Deltas vs baseline", styles["Heading2"]))
        story.append(styled_table(
            ["Execution", "Metric", "Baseline", "Value", "Delta %"],
            [[d["execution"], d["metric"], d["baseline"], d["value"], d["delta_pct"]] for d in data["deltas"]]))
    else:
        story.append(Paragraph("API-wise performance (P95/P99 from measured responses)", styles["Heading2"]))
        story.append(styled_table(
            ["Endpoint", "Module", "Req", "Err", "Err%", "Timeouts", "Avg", "P50", "P90", "P95", "P99"],
            [[r["endpoint"], r["module"], r["requests"], r["errors"], r["error_rate_pct"], r["timeouts"],
              _fmt(r["avg_ms"]), _fmt(r["p50_ms"]), _fmt(r["p90_ms"]), _fmt(r["p95_ms"]), _fmt(r["p99_ms"])]
             for r in data["api_rows"][:60]]))
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph("Bottleneck issues & recommendations", styles["Heading2"]))
        if data["issues"]:
            story.append(styled_table(
                ["Severity", "Title", "Possible cause (hypothesis)", "Recommendation"],
                [[i["severity"], i["title"], i["possible_cause"], i["recommendation"]] for i in data["issues"]]))
        else:
            story.append(Paragraph("No issues recorded for this execution.", styles["Normal"]))

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Limitations", styles["Heading2"]))
    for note in data["limitations"]:
        story.append(Paragraph(f"• {note}", styles["Normal"]))
    doc.build(story)
    return buffer.getvalue()


def _fmt(value):
    return f"{value:.0f}" if isinstance(value, (int, float)) else "—"


RENDERERS = {"xlsx": render_xlsx, "csv": render_csv, "pdf": render_pdf}
