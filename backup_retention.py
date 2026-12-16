
import re
from pathlib import Path
from datetime import datetime


BASE_DIR = Path(__file__).resolve().parent
BACKUP_DIR = BASE_DIR / "backups"

MAX_BACKUPS = 30

BACKUP_PATTERN = re.compile(
    r"monitoring_\d{8}_\d{6}_\d{6}\.db"
)


def apply_retention(
    backup_dir=BACKUP_DIR,
    max_backups=MAX_BACKUPS,
    dry_run=True
):
    backup_dir = Path(backup_dir)

    if max_backups < 1:
        raise ValueError(
            "At least one backup must be retained."
        )

    if not backup_dir.is_dir():
        raise FileNotFoundError(
            f"Backup directory not found: {backup_dir}"
        )

    print("\n" + "=" * 60)
    print("DATABASE BACKUP RETENTION")
    print("=" * 60)

    print(f"Started: {datetime.now()}")
    print(f"Maximum backups: {max_backups}")
    print(f"Dry run: {dry_run}")

    backups = sorted(
        (
            file for file in backup_dir.iterdir()
            if file.is_file()
            and not file.is_symlink()
            and BACKUP_PATTERN.fullmatch(file.name)
        ),
        key=lambda file: file.name,
        reverse=True
    )

    print(f"Existing backups: {len(backups)}")

    retained = backups[:max_backups]
    expired = backups[max_backups:]

    removed = 0

    for file in expired:

        if dry_run:
            print(f"[WOULD DELETE] {file.name}")

        else:
            file.unlink()
            removed += 1
            print(f"[DELETED] {file.name}")

    print(f"Backups selected for retention: {len(retained)}")
    print(f"Backups eligible for removal: {len(expired)}")
    print(f"Backups removed: {removed}")

    if not expired:
        print("No backup cleanup required.")

    print("BACKUP RETENTION: SUCCESSFUL")
    print("=" * 60)

    return {
        "existing": len(backups),
        "retained": len(retained),
        "eligible": len(expired),
        "removed": removed,
        "dry_run": dry_run
    }


if __name__ == "__main__":
    apply_retention(dry_run=True)
