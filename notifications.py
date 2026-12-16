import os
import smtplib
from contextlib import closing
from email.message import EmailMessage

from dotenv import load_dotenv

from database import get_connection

load_dotenv()

ALERT_TYPES = [
    "High CPU usage",
    "High RAM usage",
    "High Disk usage",
    "Workstation offline",
    "Workstation recovered",
]

ALERT_TYPE_TO_EVENT = {
    "CPU Usage": "High CPU usage",
    "RAM Usage": "High RAM usage",
    "Disk Usage": "High Disk usage",
    "Connection": "Workstation offline",
}

RESOLVED_EVENT = "Workstation recovered"


def init_notifications():
    with closing(get_connection()) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notification_settings (
                user_id INTEGER PRIMARY KEY,
                email_enabled INTEGER NOT NULL DEFAULT 0,
                cpu_enabled INTEGER NOT NULL DEFAULT 0,
                ram_enabled INTEGER NOT NULL DEFAULT 0,
                disk_enabled INTEGER NOT NULL DEFAULT 0,
                offline_enabled INTEGER NOT NULL DEFAULT 0,
                recovered_enabled INTEGER NOT NULL DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notification_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                recipient TEXT NOT NULL,
                event_type TEXT NOT NULL,
                subject TEXT NOT NULL,
                status TEXT NOT NULL,
                error_message TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


def _default_settings():
    return {
        "email_enabled": False,
        "cpu_enabled": False,
        "ram_enabled": False,
        "disk_enabled": False,
        "offline_enabled": False,
        "recovered_enabled": False,
    }


def get_notification_settings(user_id):
    with closing(get_connection()) as conn:
        row = conn.execute("""
            SELECT email_enabled, cpu_enabled, ram_enabled, disk_enabled,
                   offline_enabled, recovered_enabled
            FROM notification_settings WHERE user_id = ?
        """, (user_id,)).fetchone()
    if row is None:
        return _default_settings()
    return {k: bool(row[k]) for k in row.keys()}


def save_notification_settings(user_id, data):
    enabled = 1 if data.get("email_enabled") else 0
    vals = (
        user_id,
        enabled,
        1 if data.get("cpu_enabled") else 0,
        1 if data.get("ram_enabled") else 0,
        1 if data.get("disk_enabled") else 0,
        1 if data.get("offline_enabled") else 0,
        1 if data.get("recovered_enabled") else 0,
    )
    with closing(get_connection()) as conn, conn:
        conn.execute("""
            INSERT INTO notification_settings (
                user_id, email_enabled, cpu_enabled, ram_enabled,
                disk_enabled, offline_enabled, recovered_enabled, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                email_enabled=excluded.email_enabled,
                cpu_enabled=excluded.cpu_enabled,
                ram_enabled=excluded.ram_enabled,
                disk_enabled=excluded.disk_enabled,
                offline_enabled=excluded.offline_enabled,
                recovered_enabled=excluded.recovered_enabled,
                updated_at=CURRENT_TIMESTAMP
        """, vals)


def _event_column(event_type):
    return {
        "High CPU usage": "cpu_enabled",
        "High RAM usage": "ram_enabled",
        "High Disk usage": "disk_enabled",
        "Workstation offline": "offline_enabled",
        "Workstation recovered": "recovered_enabled",
    }.get(event_type)


def log_notification(user_id, recipient, event_type, subject, status, error_message=None):
    with closing(get_connection()) as conn, conn:
        conn.execute("""
            INSERT INTO notification_logs
                (user_id, recipient, event_type, subject, status, error_message)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, recipient, event_type, subject, status, (error_message or "")[:500]))


def get_notification_logs(limit=100):
    with closing(get_connection()) as conn:
        rows = conn.execute("""
            SELECT l.*, u.username
            FROM notification_logs l
            LEFT JOIN users u ON l.user_id = u.id
            ORDER BY l.id DESC
            LIMIT ?
        """, (limit,)).fetchall()
    return [dict(r) for r in rows]


def _smtp_config():
    host = os.environ.get("SMTP_HOST", "").strip()
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "")
    sender = os.environ.get("SMTP_FROM", user).strip() or user
    use_tls = os.environ.get("SMTP_USE_TLS", "true").lower() != "false"
    return host, port, user, password, sender, use_tls


def send_email(recipient, subject, body):
    host, port, user, password, sender, use_tls = _smtp_config()
    if not host or not sender:
        raise RuntimeError("SMTP is not configured (SMTP_HOST/SMTP_FROM missing).")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(body)
    with smtplib.SMTP(host, port, timeout=15) as smtp:
        smtp.ehlo()
        if use_tls:
            smtp.starttls()
            smtp.ehlo()
        if user:
            smtp.login(user, password)
        smtp.send_message(msg)


def notify_alert_event(event_type, workstation, message):
    column = _event_column(event_type)
    if column is None:
        return
    with closing(get_connection()) as conn:
        rows = conn.execute(f"""
            SELECT u.id, u.email
            FROM users u
            JOIN notification_settings s ON s.user_id = u.id
            WHERE s.email_enabled = 1 AND s.{column} = 1
              AND u.email IS NOT NULL AND TRIM(u.email) != ''
        """).fetchall()
    subject = f"[Linux Monitor] {event_type} - {workstation}"
    body = (
        f"Linux Workstation Monitoring System\n\n"
        f"Event: {event_type}\n"
        f"Workstation: {workstation}\n"
        f"Details: {message}\n"
    )
    for row in rows:
        recipient = row["email"]
        try:
            send_email(recipient, subject, body)
            log_notification(row["id"], recipient, event_type, subject, "Sent")
        except Exception as e:
            log_notification(row["id"], recipient, event_type, subject, "Failed", str(e))


def event_for_alert(alert_type, is_resolved):
    if is_resolved:
        return RESOLVED_EVENT
    return ALERT_TYPE_TO_EVENT.get(alert_type)
