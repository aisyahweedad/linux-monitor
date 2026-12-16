
import sqlite3
import sys
from pathlib import Path
from datetime import datetime
from contextlib import closing


BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "instance" / "monitoring.db"
BACKUP_DIR = BASE_DIR / "backups"


def create_backup():
    print("=" * 60)
    print("LINUX MONITOR - DATABASE BACKUP")
    print("=" * 60)

    if not DATABASE.is_file():
        raise FileNotFoundError(
            f"Database not found: {DATABASE}"
        )

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    backup_file = (
        BACKUP_DIR / f"monitoring_{timestamp}.db"
    )

    temp_file = backup_file.with_suffix(".tmp")

    print(f"Source: {DATABASE}")
    print(f"Destination: {backup_file}")
    print(f"Started: {datetime.now()}")

    try:
        with closing(sqlite3.connect(
            DATABASE.as_uri() + "?mode=ro",
            uri=True,
            timeout=30
        )) as source:

            with closing(sqlite3.connect(
                temp_file,
                timeout=30
            )) as destination:

                source.backup(
                    destination,
                    pages=100,
                    sleep=0.25
                )

                print("Database copy: PASSED")

                result = destination.execute(
                    "PRAGMA integrity_check"
                ).fetchall()

                if result != [("ok",)]:
                    raise RuntimeError(
                        f"Integrity check failed: {result}"
                    )

                print("Backup integrity: PASSED")

                foreign_keys = destination.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall()

                if foreign_keys:
                    raise RuntimeError(
                        "Foreign key violations detected."
                    )

                print("Foreign key check: PASSED")

                tables = destination.execute("""
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'table'
                    AND name NOT LIKE 'sqlite_%'
                    ORDER BY name
                """).fetchall()

                print("\nBackup contents:")

                for table in tables:
                    name = table[0]
                    safe_name = name.replace('"', '""')

                    count = destination.execute(
                        f'SELECT COUNT(*) FROM "{safe_name}"'
                    ).fetchone()[0]

                    print(f"  {name}: {count} records")

        temp_file.replace(backup_file)

        size_kb = backup_file.stat().st_size / 1024

        print(f"\nBackup size: {size_kb:.2f} KB")
        print(f"Completed: {datetime.now()}")
        print(f"Backup file: {backup_file.name}")
        print("=" * 60)
        print("DATABASE BACKUP: SUCCESSFUL")
        print("=" * 60)

        return backup_file

    except Exception:
        if temp_file.exists():
            temp_file.unlink()

        raise


if __name__ == "__main__":
    try:
        create_backup()

    except Exception as error:
        print(f"\nBackup error: {error}")
        print("DATABASE BACKUP: FAILED")
        sys.exit(1)
