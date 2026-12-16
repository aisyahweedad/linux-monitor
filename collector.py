import time
from datetime import datetime

from database import (
    init_database,
    register_workstation,
    update_workstation_status,
    save_monitoring_log
)

from ssh_monitor import (
    WORKSTATIONS,
    get_all_workstations
)

from alerts import (
    init_alerts,
    check_alerts
)

from notifications import init_notifications


COLLECTION_INTERVAL = 60


# ==========================================
# COLLECT MONITORING DATA
# ==========================================

def collect_monitoring_data():

    print(
        f"\nCollecting data at "
        f"{datetime.now():%Y-%m-%d %H:%M:%S}"
    )

    workstations = get_all_workstations()

    for ws in workstations:

        try:

            name = ws["name"]
            status = ws["status"]
            hostname = ws.get("hostname")

            # Register workstation
            register_workstation(
                name=name,
                hostname=hostname,
                ssh_alias=WORKSTATIONS[name]
            )

            # Update workstation status
            update_workstation_status(
                name=name,
                status=status,
                hostname=hostname
            )

            # Save monitoring history
            if status == "Online":

                save_monitoring_log(
                    workstation_name=name,
                    cpu_usage=ws.get("cpu"),
                    ram_usage=ws.get("ram"),
                    disk_usage=ws.get("disk"),
                    uptime=ws.get("uptime")
                )

                print(f"[SAVED] {name}")
                print(f"  RAM: {ws.get('ram')}%")
                print(f"  Disk: {ws.get('disk')}%")
                print(f"  Uptime: {ws.get('uptime')}")

            else:

                print(f"[OFFLINE] {name}")

            # Check automatic alerts
            check_alerts(ws)

        except Exception as error:

            print(f"Workstation processing error: {error}")


# ==========================================
# MAIN PROGRAM
# ==========================================

def main():

    init_database()
    init_alerts()
    init_notifications()

    print("=" * 50)
    print("Linux Workstation Monitoring Collector")
    print("=" * 50)

    print("Database recording: Enabled")
    print("Automatic alert detection: Enabled")
    print("Collection interval: 60 seconds")
    print("Press Ctrl+C to stop.")

    try:

        while True:

            try:

                collect_monitoring_data()

            except Exception as error:

                print(f"Collection error: {error}")

            time.sleep(COLLECTION_INTERVAL)

    except KeyboardInterrupt:

        print("\nMonitoring collector stopped.")


if __name__ == "__main__":

    main()