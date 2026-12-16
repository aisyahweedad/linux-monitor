from database import get_connection
from notifications import notify_alert_event, event_for_alert


# ==========================================
# ALERT THRESHOLDS
# ==========================================

RAM_WARNING = 80
RAM_CRITICAL = 95

DISK_WARNING = 80
DISK_CRITICAL = 90

CPU_WARNING = 80
CPU_CRITICAL = 95


# ==========================================
# CREATE ALERTS TABLE
# ==========================================

def init_alerts():

    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workstation_name TEXT NOT NULL,
                alert_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT DEFAULT 'Active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                resolved_at TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_active_alert
            ON alerts(workstation_name, alert_type)
            WHERE status = 'Active'
        """)

    print("Alerts table initialized successfully!")


# ==========================================
# CREATE OR UPDATE ALERT
# ==========================================

def create_alert(name, alert_type, severity, message):

    notify = False
    notify_message = message

    with get_connection() as conn:

        existing = conn.execute("""
            SELECT id, severity
            FROM alerts
            WHERE workstation_name = ?
            AND alert_type = ?
            AND status = 'Active'
        """, (name, alert_type)).fetchone()

        if existing is None:

            conn.execute("""
                INSERT INTO alerts (
                    workstation_name,
                    alert_type,
                    severity,
                    message
                )
                VALUES (?, ?, ?, ?)
            """, (name, alert_type, severity, message))

            print(f"[ALERT] {name}: {message}")
            notify = True

        else:

            conn.execute("""
                UPDATE alerts
                SET severity = ?, message = ?
                WHERE id = ?
            """, (severity, message, existing["id"]))

            # notify on severity escalation (e.g. Warning -> Critical)
            if existing["severity"] != severity:
                notify = True
                notify_message = message

    if notify:
        event = event_for_alert(alert_type, is_resolved=False)
        if event:
            notify_alert_event(event, name, notify_message)


# ==========================================
# RESOLVE ALERT
# ==========================================

def resolve_alert(name, alert_type):

    resolved = False
    with get_connection() as conn:

        result = conn.execute("""
            UPDATE alerts

            SET status = 'Resolved',
                resolved_at = CURRENT_TIMESTAMP

            WHERE workstation_name = ?
            AND alert_type = ?
            AND status = 'Active'
        """, (name, alert_type))

        if result.rowcount > 0:

            print(f"[RESOLVED] {name}: {alert_type}")
            resolved = True

    if resolved:
        event = event_for_alert(alert_type, is_resolved=True)
        if event:
            label = "Workstation is back online." if alert_type == "Connection" else f"{alert_type} returned to normal."
            notify_alert_event(event, name, label)


def resolve_all_alerts_for_workstation(name):

    with get_connection() as conn:

        conn.execute("""
            UPDATE alerts
            SET status = 'Resolved',
                resolved_at = CURRENT_TIMESTAMP
            WHERE workstation_name = ?
            AND status = 'Active'
        """, (name,))


# ==========================================
# CHECK WORKSTATION ALERTS
# ==========================================

def check_alerts(ws):

    name = ws["name"]
    status = ws["status"]

    # Check workstation connection
    if status != "Online":

        create_alert(
            name,
            "Connection",
            "Critical",
            "Workstation is unreachable through SSH."
        )

        return

    else:

        resolve_alert(name, "Connection")


    # Check RAM usage
    ram = ws.get("ram")

    if ram is not None:

        ram = float(ram)

        if ram >= RAM_CRITICAL:

            create_alert(
                name,
                "RAM Usage",
                "Critical",
                f"Critical RAM usage: {ram}%"
            )

        elif ram >= RAM_WARNING:

            create_alert(
                name,
                "RAM Usage",
                "Warning",
                f"High RAM usage: {ram}%"
            )

        else:

            resolve_alert(name, "RAM Usage")


    # Check disk usage
    disk = ws.get("disk")

    if disk is not None:

        disk = float(disk)

        if disk >= DISK_CRITICAL:

            create_alert(
                name,
                "Disk Usage",
                "Critical",
                f"Critical disk usage: {disk}%"
            )

        elif disk >= DISK_WARNING:

            create_alert(
                name,
                "Disk Usage",
                "Warning",
                f"High disk usage: {disk}%"
            )

        else:

            resolve_alert(name, "Disk Usage")

    # Check CPU usage
    cpu = ws.get("cpu")

    if cpu is not None:

        cpu = float(cpu)

        if cpu >= CPU_CRITICAL:

            create_alert(
                name,
                "CPU Usage",
                "Critical",
                f"Critical CPU usage: {cpu}%"
            )

        elif cpu >= CPU_WARNING:

            create_alert(
                name,
                "CPU Usage",
                "Warning",
                f"High CPU usage: {cpu}%"
            )

        else:

            resolve_alert(name, "CPU Usage")


# ==========================================
# RETRIEVE ALL ALERTS
# ==========================================

def get_alerts():

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT *
            FROM alerts
            ORDER BY
                CASE
                    WHEN status = 'Active' THEN 0
                    ELSE 1
                END,
                id DESC
        """).fetchall()

        return [dict(row) for row in rows]


# ==========================================
# COUNT ACTIVE ALERTS
# ==========================================

def get_active_alert_count():

    with get_connection() as conn:

        row = conn.execute("""
            SELECT COUNT(*) AS total
            FROM alerts
            WHERE status = 'Active'
        """).fetchone()

        return row["total"]


# ==========================================
# MAIN PROGRAM
# ==========================================

if __name__ == "__main__":

    init_alerts()

    print("\nCurrent alerts:")

    for alert in get_alerts():

        print(alert)
