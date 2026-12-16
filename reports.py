import csv
import io

from contextlib import closing
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

from database import get_connection

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet

from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle
)


# ==========================================
# TIMEZONE CONFIGURATION
# ==========================================

MALAYSIA_TZ = timezone(timedelta(hours=8))


def malaysia_time(timestamp):

    if not timestamp:
        return "-"

    dt = datetime.fromisoformat(timestamp)

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    return dt.astimezone(MALAYSIA_TZ).strftime(
        "%d/%m/%Y %H:%M:%S"
    )


def get_date_range(start_date, end_date):

    start = datetime.strptime(
        start_date, "%Y-%m-%d"
    ).replace(tzinfo=MALAYSIA_TZ)

    end = datetime.strptime(
        end_date, "%Y-%m-%d"
    ).replace(tzinfo=MALAYSIA_TZ)

    if start > end:
        raise ValueError("Start date cannot be after end date.")

    end += timedelta(days=1)

    return (
        start.astimezone(timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S"
        ),
        end.astimezone(timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
    )


# ==========================================
# RETRIEVE REPORT DATA
# ==========================================

def get_report_data(workstation, start_date, end_date):

    start_utc, end_utc = get_date_range(
        start_date,
        end_date
    )

    query = """
        SELECT
            workstations.name AS workstation,
            monitoring_logs.cpu_usage,
            monitoring_logs.ram_usage,
            monitoring_logs.disk_usage,
            monitoring_logs.uptime,
            monitoring_logs.timestamp

        FROM monitoring_logs

        JOIN workstations
        ON monitoring_logs.workstation_id = workstations.id

        WHERE monitoring_logs.timestamp >= ?
        AND monitoring_logs.timestamp < ?
    """

    params = [start_utc, end_utc]

    if workstation != "all":

        query += " AND workstations.name = ?"
        params.append(workstation)

    query += " ORDER BY monitoring_logs.timestamp ASC"

    with closing(get_connection()) as conn:

        rows = conn.execute(
            query,
            params
        ).fetchall()

        records = [dict(row) for row in rows]

    for record in records:

        record["timestamp"] = malaysia_time(
            record["timestamp"]
        )

    return records


# ==========================================
# CALCULATE PERFORMANCE SUMMARY
# ==========================================

def calculate_summary(records):

    ram_values = [
        r["ram_usage"]
        for r in records
        if r["ram_usage"] is not None
    ]

    disk_values = [
        r["disk_usage"]
        for r in records
        if r["disk_usage"] is not None
    ]

    return {

        "total_records": len(records),

        "average_ram": (
            round(sum(ram_values) / len(ram_values), 2)
            if ram_values else None
        ),

        "maximum_ram": (
            round(max(ram_values), 2)
            if ram_values else None
        ),

        "minimum_ram": (
            round(min(ram_values), 2)
            if ram_values else None
        ),

        "average_disk": (
            round(sum(disk_values) / len(disk_values), 2)
            if disk_values else None
        ),

        "maximum_disk": (
            round(max(disk_values), 2)
            if disk_values else None
        ),

        "minimum_disk": (
            round(min(disk_values), 2)
            if disk_values else None
        )
    }


# ==========================================
# RETRIEVE ALERT SUMMARY
# ==========================================

def get_alert_summary(workstation, start_date, end_date):

    start_utc, end_utc = get_date_range(
        start_date,
        end_date
    )

    query = """
        SELECT severity, status
        FROM alerts
        WHERE created_at >= ?
        AND created_at < ?
    """

    params = [start_utc, end_utc]

    if workstation != "all":

        query += " AND workstation_name = ?"
        params.append(workstation)

    with closing(get_connection()) as conn:

        rows = conn.execute(
            query,
            params
        ).fetchall()

    return {

        "total_alerts": len(rows),

        "critical_alerts": sum(
            1 for r in rows
            if r["severity"] == "Critical"
        ),

        "warning_alerts": sum(
            1 for r in rows
            if r["severity"] == "Warning"
        ),

        "active_alerts": sum(
            1 for r in rows
            if r["status"] == "Active"
        ),

        "resolved_alerts": sum(
            1 for r in rows
            if r["status"] == "Resolved"
        )
    }


# ==========================================
# GENERATE COMPLETE REPORT
# ==========================================

def generate_report(workstation, start_date, end_date):

    records = get_report_data(
        workstation,
        start_date,
        end_date
    )

    summary = calculate_summary(records)

    alert_summary = get_alert_summary(
        workstation,
        start_date,
        end_date
    )

    return {

        "workstation": workstation,

        "start_date": start_date,

        "end_date": end_date,

        "generated_at": datetime.now(
            MALAYSIA_TZ
        ).strftime("%d/%m/%Y %H:%M:%S"),

        "summary": summary,

        "alerts": alert_summary,

        "records": records
    }


# ==========================================
# GENERATE CSV FILE
# ==========================================

def safe_csv_text(value):

    text = "" if value is None else str(value)

    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text

    return text


def export_csv(report):

    output = io.StringIO()

    writer = csv.writer(output)

    writer.writerow([
        "Workstation",
        "RAM Usage (%)",
        "Disk Usage (%)",
        "Uptime",
        "Timestamp (Malaysia)"
    ])

    for record in report["records"]:

        writer.writerow([
            safe_csv_text(record["workstation"]),
            record["ram_usage"],
            record["disk_usage"],
            safe_csv_text(record["uptime"]),
            record["timestamp"]
        ])

    return io.BytesIO(
        output.getvalue().encode("utf-8-sig")
    )


# ==========================================
# FORMAT PERCENTAGE
# ==========================================

def format_percentage(value):

    if value is None:
        return "N/A"

    return f"{value}%"


# ==========================================
# GENERATE PDF REPORT
# ==========================================

def export_pdf(report):

    buffer = io.BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=30,
        leftMargin=30,
        topMargin=30,
        bottomMargin=30
    )

    styles = getSampleStyleSheet()

    elements = []

    summary = report["summary"]
    alerts = report["alerts"]

    workstation = (
        "All Workstations"
        if report["workstation"] == "all"
        else report["workstation"]
    )

    # Report title

    elements.append(
        Paragraph(
            "Linux Workstation Monitoring System",
            styles["Title"]
        )
    )

    elements.append(
        Paragraph(
            "Workstation Performance Report",
            styles["Heading2"]
        )
    )

    elements.append(Spacer(1, 12))

    # Report information

    information = [
        ["Workstation", workstation],
        ["Start Date", report["start_date"]],
        ["End Date", report["end_date"]],
        ["Generated At", report["generated_at"]],
        ["Timezone", "Malaysia Time (UTC+8)"]
    ]

    info_table = Table(
        information,
        colWidths=[150, 300],
        hAlign="LEFT"
    )

    info_table.setStyle(TableStyle([

        ("BACKGROUND", (0, 0), (0, -1),
         colors.HexColor("#e5e7eb")),

        ("GRID", (0, 0), (-1, -1),
         0.5, colors.lightgrey),

        ("FONTNAME", (0, 0), (0, -1),
         "Helvetica-Bold"),

        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),

        ("TOPPADDING", (0, 0), (-1, -1), 8)

    ]))

    elements.append(info_table)

    elements.append(Spacer(1, 20))

    # Performance summary

    elements.append(
        Paragraph(
            "Performance Summary",
            styles["Heading2"]
        )
    )

    summary_data = [

        ["Metric", "Value"],

        ["Total Monitoring Records",
         summary["total_records"]],

        ["Average RAM Usage",
         format_percentage(summary["average_ram"])],

        ["Maximum RAM Usage",
         format_percentage(summary["maximum_ram"])],

        ["Minimum RAM Usage",
         format_percentage(summary["minimum_ram"])],

        ["Average Disk Usage",
         format_percentage(summary["average_disk"])],

        ["Maximum Disk Usage",
         format_percentage(summary["maximum_disk"])],

        ["Minimum Disk Usage",
         format_percentage(summary["minimum_disk"])]
    ]

    elements.append(
        create_pdf_table(
            summary_data,
            [250, 200]
        )
    )

    elements.append(Spacer(1, 20))

    # Alert summary

    elements.append(
        Paragraph(
            "Alert Summary",
            styles["Heading2"]
        )
    )

    alert_data = [

        ["Alert Category", "Total"],

        ["Total Alerts", alerts["total_alerts"]],

        ["Critical Alerts", alerts["critical_alerts"]],

        ["Warning Alerts", alerts["warning_alerts"]],

        ["Active Alerts", alerts["active_alerts"]],

        ["Resolved Alerts", alerts["resolved_alerts"]]
    ]

    elements.append(
        create_pdf_table(
            alert_data,
            [250, 200]
        )
    )

    elements.append(Spacer(1, 10))

    elements.append(
        Paragraph(
            "Alert totals include alerts created within "
            "the selected date range. Status and severity "
            "reflect their current recorded values.",
            styles["Normal"]
        )
    )

    elements.append(Spacer(1, 20))

    # Monitoring records

    elements.append(
        Paragraph(
            "Recent Monitoring Records",
            styles["Heading2"]
        )
    )

    records = report["records"]

    if not records:

        elements.append(
            Paragraph(
                "No monitoring records found for "
                "the selected date range.",
                styles["Normal"]
            )
        )

    else:

        record_data = [[
            "Workstation",
            "RAM Usage",
            "Disk Usage",
            "Uptime",
            "Timestamp (MYT)"
        ]]

        # Include latest 100 records in PDF

        for record in reversed(records[-100:]):

            record_data.append([

                Paragraph(
                    escape(str(record["workstation"])),
                    styles["Normal"]
                ),

                format_percentage(
                    record["ram_usage"]
                ),

                format_percentage(
                    record["disk_usage"]
                ),

                Paragraph(
                    escape(str(record["uptime"] or "N/A")),
                    styles["Normal"]
                ),

                record["timestamp"]
            ])

        elements.append(
            create_pdf_table(
                record_data,
                [150, 90, 90, 170, 160]
            )
        )

        elements.append(Spacer(1, 10))

        elements.append(
            Paragraph(
                f"Showing {min(len(records), 100)} "
                f"of {len(records)} monitoring records. "
                "Download the CSV file for all records.",
                styles["Normal"]
            )
        )

    document.build(elements)

    buffer.seek(0)

    return buffer


# ==========================================
# PDF TABLE DESIGN
# ==========================================

def create_pdf_table(data, widths):

    table = Table(
        data,
        colWidths=widths,
        repeatRows=1,
        hAlign="LEFT"
    )

    table.setStyle(TableStyle([

        ("BACKGROUND", (0, 0), (-1, 0),
         colors.HexColor("#111827")),

        ("TEXTCOLOR", (0, 0), (-1, 0),
         colors.white),

        ("FONTNAME", (0, 0), (-1, 0),
         "Helvetica-Bold"),

        ("FONTSIZE", (0, 0), (-1, -1), 10),

        ("GRID", (0, 0), (-1, -1),
         0.5, colors.lightgrey),

        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#f3f4f6")]),

        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),

        ("TOPPADDING", (0, 0), (-1, -1), 8),

        ("BOTTOMPADDING", (0, 0), (-1, -1), 8)

    ]))

    return table


# ==========================================
# TEST REPORT GENERATION
# ==========================================

if __name__ == "__main__":

    today = datetime.now(MALAYSIA_TZ).date()

    start = today - timedelta(days=7)

    report = generate_report(
        "all",
        start.isoformat(),
        today.isoformat()
    )

    print("=" * 50)
    print("WORKSTATION PERFORMANCE REPORT")
    print("=" * 50)

    print("Start Date:", report["start_date"])
    print("End Date:", report["end_date"])

    print("\nPERFORMANCE SUMMARY")

    for key, value in report["summary"].items():

        print(f"{key}: {value}")

    print("\nALERT SUMMARY")

    for key, value in report["alerts"].items():

        print(f"{key}: {value}")

    with open("test_report.csv", "wb") as file:

        file.write(export_csv(report).getvalue())

    with open("test_report.pdf", "wb") as file:

        file.write(export_pdf(report).getvalue())

    print("\nCSV report generated successfully!")
    print("PDF report generated successfully!")