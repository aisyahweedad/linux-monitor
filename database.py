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
                status TEXT DEFAULT 'Unknown',
                date_added TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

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
# REGISTER WORKSTATION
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
# UPDATE WORKSTATION STATUS
# ==========================================

def update_workstation_status(name, status, hostname=None):

    with get_connection() as conn:

        if hostname is None:
            conn.execute("""
                UPDATE workstations
                SET status = ?
                WHERE name = ?
            """, (status, name))

        else:
            conn.execute("""
                UPDATE workstations
                SET status = ?, hostname = ?
                WHERE name = ?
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
            WHERE name = ?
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