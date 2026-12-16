import sqlite3
from pathlib import Path


# ==========================================
# DATABASE CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
DB_DIR = BASE_DIR / "instance"
DB_PATH = DB_DIR / "monitoring.db"


# ==========================================
# CONNECT TO DATABASE
# ==========================================

def get_connection():

    DB_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH, timeout=10)

    conn.row_factory = sqlite3.Row

    conn.execute("PRAGMA foreign_keys = ON")

    return conn


# ==========================================
# CREATE DATABASE TABLES
# ==========================================

def init_database():

    with get_connection() as conn:

        # Workstations table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS workstations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                hostname TEXT,
                ssh_alias TEXT NOT NULL,
                description TEXT DEFAULT '',
                status TEXT DEFAULT 'Unknown',
                monitoring_enabled INTEGER NOT NULL DEFAULT 1,
                is_archived INTEGER NOT NULL DEFAULT 0,
                date_added TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Migrate existing workstations table
        columns = [
            row["name"]
            for row in conn.execute("PRAGMA table_info(workstations)").fetchall()
        ]

        if "description" not in columns:
            conn.execute(
                "ALTER TABLE workstations ADD COLUMN description TEXT DEFAULT ''"
            )

        if "monitoring_enabled" not in columns:
            conn.execute(
                "ALTER TABLE workstations ADD COLUMN monitoring_enabled INTEGER NOT NULL DEFAULT 1"
            )

        if "is_archived" not in columns:
            conn.execute(
                "ALTER TABLE workstations ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0"
            )

        # Monitoring logs table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS monitoring_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workstation_id INTEGER NOT NULL,
                cpu_usage REAL,
                ram_usage REAL,
                disk_usage REAL,
                uptime TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (workstation_id)
                REFERENCES workstations(id)
            )
        """)

        # Index for faster history searches
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_monitoring_history
            ON monitoring_logs(workstation_id, timestamp)
        """)

    print("Database initialized successfully!")


# ==========================================
# WORKSTATION VALIDATION
# ==========================================

def _clean_name(name):
    return " ".join((name or "").strip().split())


def _clean_alias(alias):
    return (alias or "").strip()


def validate_workstation_input(name, ssh_alias, description=""):
    name = _clean_name(name)
    ssh_alias = _clean_alias(ssh_alias)
    description = (description or "").strip()

    if not name or len(name) > 64:
        return False, "Workstation name is required (max 64 characters).", name, ssh_alias, description

    import re
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}", name):
        return False, "Name may contain letters, numbers, spaces, dot, dash, underscore.", name, ssh_alias, description

    if not ssh_alias or len(ssh_alias) > 128:
        return False, "SSH alias is required (max 128 characters).", name, ssh_alias, description

    if not re.fullmatch(r"[A-Za-z0-9._@-]+", ssh_alias):
        return False, "SSH alias contains invalid characters.", name, ssh_alias, description

    if len(description) > 200:
        return False, "Description is too long (max 200 characters).", name, ssh_alias, description

    return True, "", name, ssh_alias, description


# ==========================================
# REGISTER / UPSERT WORKSTATION (internal)
# ==========================================

def register_workstation(name, hostname, ssh_alias):

    with get_connection() as conn:

        conn.execute("""
            INSERT INTO workstations
                (name, hostname, ssh_alias, status)

            VALUES (?, ?, ?, 'Unknown')

            ON CONFLICT(name) DO UPDATE SET
                hostname = excluded.hostname,
                ssh_alias = excluded.ssh_alias
        """, (name, hostname, ssh_alias))


# ==========================================
# WORKSTATION MANAGEMENT
# ==========================================

def add_workstation(name, ssh_alias, description=""):

    ok, msg, name, ssh_alias, description = validate_workstation_input(
        name, ssh_alias, description
    )
    if not ok:
        return False, msg, None

    with get_connection() as conn:

        existing = conn.execute("""
            SELECT id, is_archived
            FROM workstations
            WHERE lower(name) = lower(?)
        """, (name,)).fetchone()

        if existing:
            if existing["is_archived"]:
                conn.execute("""
                    UPDATE workstations
                    SET name = ?, ssh_alias = ?, description = ?,
                        monitoring_enabled = 1, is_archived = 0,
                        status = 'Unknown', hostname = NULL
                    WHERE id = ?
                """, (name, ssh_alias, description, existing["id"]))
                return True, "Workstation added successfully.", existing["id"]
            return False, "A workstation with this name already exists.", None

        alias = conn.execute("""
            SELECT id FROM workstations
            WHERE ssh_alias = ? AND is_archived = 0
        """, (ssh_alias,)).fetchone()

        if alias:
            return False, "This SSH alias is already used by an active workstation.", None

        cur = conn.execute("""
            INSERT INTO workstations
                (name, hostname, ssh_alias, description, status, monitoring_enabled, is_archived)
            VALUES (?, NULL, ?, ?, 'Unknown', 1, 0)
        """, (name, ssh_alias, description))

        return True, "Workstation added successfully.", cur.lastrowid


def update_workstation(workstation_id, name, ssh_alias, description=""):

    ok, msg, name, ssh_alias, description = validate_workstation_input(
        name, ssh_alias, description
    )
    if not ok:
        return False, msg

    with get_connection() as conn:

        row = conn.execute("""
            SELECT * FROM workstations WHERE id = ? AND is_archived = 0
        """, (workstation_id,)).fetchone()

        if row is None:
            return False, "Workstation not found."

        dup = conn.execute("""
            SELECT id FROM workstations
            WHERE lower(name) = lower(?) AND id != ? AND is_archived = 0
        """, (name, workstation_id)).fetchone()

        if dup:
            return False, "Another workstation already uses this name."

        alias = conn.execute("""
            SELECT id FROM workstations
            WHERE ssh_alias = ? AND id != ? AND is_archived = 0
        """, (ssh_alias, workstation_id)).fetchone()

        if alias:
            return False, "Another workstation already uses this SSH alias."

        old_name = row["name"]

        conn.execute("""
            UPDATE workstations
            SET name = ?, ssh_alias = ?, description = ?
            WHERE id = ?
        """, (name, ssh_alias, description, workstation_id))

        if old_name != name:
            conn.execute("""
                UPDATE alerts SET workstation_name = ? WHERE workstation_name = ?
            """, (name, old_name))

    return True, "Workstation updated successfully."


def archive_workstation(workstation_id):

    with get_connection() as conn:

        row = conn.execute("""
            SELECT id, name FROM workstations WHERE id = ? AND is_archived = 0
        """, (workstation_id,)).fetchone()

        if row is None:
            return False, "Workstation not found."

        conn.execute("""
            UPDATE workstations
            SET is_archived = 1, monitoring_enabled = 0, status = 'Archived'
            WHERE id = ?
        """, (workstation_id,))

    return True, "Workstation removed from active monitoring."


def set_workstation_monitoring(workstation_id, enabled):

    value = 1 if enabled else 0

    with get_connection() as conn:

        row = conn.execute("""
            SELECT id FROM workstations WHERE id = ? AND is_archived = 0
        """, (workstation_id,)).fetchone()

        if row is None:
            return False, "Workstation not found."

        if value:
            conn.execute("""
                UPDATE workstations
                SET monitoring_enabled = 1, status = CASE WHEN status = 'Disabled' THEN 'Unknown' ELSE status END
                WHERE id = ?
            """, (workstation_id,))
        else:
            conn.execute("""
                UPDATE workstations
                SET monitoring_enabled = 0, status = 'Disabled'
                WHERE id = ?
            """, (workstation_id,))

    return True, "Monitoring updated."


def get_workstation_by_id(workstation_id):

    with get_connection() as conn:
        row = conn.execute("""
            SELECT * FROM workstations WHERE id = ? AND is_archived = 0
        """, (workstation_id,)).fetchone()
        return dict(row) if row else None


def get_managed_workstations(search=""):

    with get_connection() as conn:

        if search:
            q = f"%{search.strip().lower()}%"
            rows = conn.execute("""
                SELECT * FROM workstations
                WHERE is_archived = 0
                  AND (lower(name) LIKE ? OR lower(ssh_alias) LIKE ?
                       OR lower(COALESCE(hostname,'')) LIKE ?
                       OR lower(COALESCE(description,'')) LIKE ?)
                ORDER BY id
            """, (q, q, q, q)).fetchall()
        else:
            rows = conn.execute("""
                SELECT * FROM workstations
                WHERE is_archived = 0
                ORDER BY id
            """).fetchall()

        return [dict(row) for row in rows]


def get_active_workstations():

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT * FROM workstations
            WHERE is_archived = 0
            ORDER BY id
        """).fetchall()

        return [dict(row) for row in rows]


def get_enabled_workstations():

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT * FROM workstations
            WHERE is_archived = 0 AND monitoring_enabled = 1
            ORDER BY id
        """).fetchall()

        return [dict(row) for row in rows]


# ==========================================
# UPDATE WORKSTATION STATUS
# ==========================================

def update_workstation_status(name, status, hostname=None):

    with get_connection() as conn:

        if hostname is None:
            conn.execute("""
                UPDATE workstations
                SET status = ?
                WHERE name = ? AND is_archived = 0
            """, (status, name))

        else:
            conn.execute("""
                UPDATE workstations
                SET status = ?, hostname = ?
                WHERE name = ? AND is_archived = 0
            """, (status, hostname, name))


# ==========================================
# SAVE MONITORING HISTORY
# ==========================================

def save_monitoring_log(
    workstation_name,
    cpu_usage,
    ram_usage,
    disk_usage,
    uptime
):

    with get_connection() as conn:

        workstation = conn.execute("""
            SELECT id
            FROM workstations
            WHERE name = ? AND is_archived = 0
        """, (workstation_name,)).fetchone()

        if workstation is None:
            print(f"Workstation not found: {workstation_name}")
            return

        conn.execute("""
            INSERT INTO monitoring_logs (
                workstation_id,
                cpu_usage,
                ram_usage,
                disk_usage,
                uptime
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            workstation["id"],
            cpu_usage,
            ram_usage,
            disk_usage,
            uptime
        ))


# ==========================================
# GET ALL WORKSTATIONS
# ==========================================

def get_workstations():

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT *
            FROM workstations
            WHERE is_archived = 0
            ORDER BY id
        """).fetchall()

        return [dict(row) for row in rows]


# ==========================================
# GET LAST SUCCESSFUL COLLECTION TIMES
# ==========================================

def get_last_collection_times():

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                workstations.name AS name,
                MAX(monitoring_logs.timestamp) AS last_collected

            FROM monitoring_logs

            JOIN workstations
            ON monitoring_logs.workstation_id = workstations.id

            WHERE workstations.is_archived = 0

            GROUP BY workstations.name
        """).fetchall()

        return {
            row["name"]: row["last_collected"]
            for row in rows
        }


# ==========================================
# GET MONITORING HISTORY
# ==========================================

def get_monitoring_history(workstation_name, limit=100):

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                monitoring_logs.id,
                workstations.name,
                monitoring_logs.cpu_usage,
                monitoring_logs.ram_usage,
                monitoring_logs.disk_usage,
                monitoring_logs.uptime,
                monitoring_logs.timestamp

            FROM monitoring_logs

            JOIN workstations
            ON monitoring_logs.workstation_id = workstations.id

            WHERE workstations.name = ?

            ORDER BY monitoring_logs.id DESC

            LIMIT ?
        """, (workstation_name, limit)).fetchall()

        return [dict(row) for row in rows]


# ==========================================
# DISPLAY DATABASE INFORMATION
# ==========================================

def display_workstations():

    workstations = get_workstations()

    print("\nREGISTERED WORKSTATIONS")
    print("=" * 50)

    for ws in workstations:

        print(f"ID       : {ws['id']}")
        print(f"Name     : {ws['name']}")
        print(f"Hostname : {ws['hostname']}")
        print(f"SSH Alias: {ws['ssh_alias']}")
        print(f"Status   : {ws['status']}")
        print("-" * 50)


# ==========================================
# MAIN PROGRAM
# ==========================================

if __name__ == "__main__":

    # Create database and tables
    init_database()

    # Import your existing SSH workstation configuration
    from ssh_monitor import WORKSTATIONS

    # Register both workstations automatically
    for name, ssh_alias in WORKSTATIONS.items():

        register_workstation(
            name=name,
            hostname=None,
            ssh_alias=ssh_alias
        )

    print("Workstations registered successfully!")

    # Display registered workstations
    display_workstations()
