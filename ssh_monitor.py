import subprocess
import sys

_NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}

WORKSTATIONS = {
    "Workstation 1": "work",
    "Workstation 2": "mypc"
}


def _ssh_run(ssh_alias, command, timeout=15):
    return subprocess.run(
        [
            "ssh",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=5",
            ssh_alias,
            command
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        **_NO_WINDOW
    )


def get_workstation_info(name, ssh_alias):

    command = """
hostname
free -b
df -P /
cat /proc/uptime
head -n1 /proc/stat
sleep 1
head -n1 /proc/stat
"""

    try:
        result = _ssh_run(ssh_alias, command)

        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip())

        lines = result.stdout.strip().splitlines()

        # Hostname
        hostname = lines[0].strip()

        # RAM: find the Mem: line
        memory_line = next(
            line for line in lines
            if line.strip().startswith("Mem:")
        )

        memory = memory_line.split()

        total_ram = int(memory[1])
        available_ram = int(memory[6])

        ram_usage = round(
            (1 - available_ram / total_ram) * 100, 1
        )

        # Disk: find the filesystem data line
        disk_line = next(
            line for line in lines
            if line.strip().endswith("/")
            and "%" in line
        )

        disk = disk_line.split()
        disk_usage = int(disk[-2].replace("%", ""))

        # Uptime: find the numeric /proc/uptime line
        uptime_line = next(
            line for line in reversed(lines)
            if len(line.split()) == 2
            and all(
                part.replace(".", "", 1).isdigit()
                for part in line.split()
            )
        )

        uptime_seconds = float(uptime_line.split()[0])

        days = int(uptime_seconds // 86400)
        hours = int((uptime_seconds % 86400) // 3600)

        # CPU: compute usage from two /proc/stat samples
        cpu_usage = None
        cpu_lines = [line for line in lines if line.startswith("cpu ")]

        if len(cpu_lines) >= 2:
            def _cpu_vals(line):
                vals = [float(x) for x in line.split()[1:]]
                idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
                return idle, sum(vals)

            idle1, total1 = _cpu_vals(cpu_lines[0])
            idle2, total2 = _cpu_vals(cpu_lines[1])
            total_delta = total2 - total1
            idle_delta = idle2 - idle1

            if total_delta > 0:
                cpu_usage = round((1 - idle_delta / total_delta) * 100, 1)

        return {
            "name": name,
            "hostname": hostname,
            "status": "Online",
            "cpu": cpu_usage,
            "ram": ram_usage,
            "disk": disk_usage,
            "uptime": f"{days} days, {hours} hours"
        }

    except Exception as e:
        return {
            "name": name,
            "status": "Offline",
            "cpu": None,
            "ram": None,
            "disk": None,
            "uptime": "N/A",
            "error": str(e)
        }


def test_ssh_connection(ssh_alias):
    try:
        result = _ssh_run(ssh_alias, "hostname", timeout=10)
        if result.returncode == 0:
            hostname = result.stdout.strip().splitlines()[0].strip() if result.stdout.strip() else ""
            return True, f"Connection successful. Hostname: {hostname}" if hostname else "Connection successful."
        err = result.stderr.strip() or "SSH connection failed."
        return False, err[:300]
    except subprocess.TimeoutExpired:
        return False, "Connection timed out."
    except Exception as e:
        return False, str(e)[:300]


def get_all_workstations():
    from database import get_enabled_workstations
    workstations = get_enabled_workstations()
    return [
        get_workstation_info(ws["name"], ws["ssh_alias"])
        for ws in workstations
    ]


def get_workstation_inventory(name, ssh_alias):

    command = r"""
echo '===HOST==='
hostname
echo '===OS==='
(grep PRETTY_NAME /etc/os-release 2>/dev/null | cut -d= -f2- | tr -d '"') || uname -o
echo '===KERNEL==='
uname -r
echo '===CPU==='
(grep -m1 'model name' /proc/cpuinfo 2>/dev/null | cut -d: -f2 | sed 's/^ *//')
echo '===CORES==='
nproc 2>/dev/null || grep -c ^processor /proc/cpuinfo
echo '===MEM==='
free -b 2>/dev/null | awk '/Mem:/{print $2}'
echo '===DISK==='
df -B1 -P / 2>/dev/null | awk 'NR==2{print $2}'
echo '===GPU==='
(lspci 2>/dev/null | grep -iE 'vga|3d|display' | head -n1 | sed 's/.*: //' | sed 's/^ *//') || echo ''
echo '===ARCH==='
uname -m
"""

    def _section(text, key):
        marker = f"==={key}==="
        if marker not in text:
            return ""
        part = text.split(marker, 1)[1]
        for nxt in ["HOST","OS","KERNEL","CPU","CORES","MEM","DISK","GPU","ARCH"]:
            m = f"==={nxt}==="
            if m in part:
                part = part.split(m, 1)[0]
        return part.strip()

    def _fmt_bytes(val):
        try:
            n = int(str(val).strip())
        except Exception:
            v = str(val).strip()
            return v or "N/A"
        gib = n / (1024 ** 3)
        if gib >= 1024:
            return f"{gib/1024:.1f} TiB ({n} bytes)"
        return f"{gib:.1f} GiB"

    try:
        result = _ssh_run(ssh_alias, command)

        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "SSH command failed")

        out = result.stdout
        mem_raw = _section(out, "MEM")
        disk_raw = _section(out, "DISK")

        return {
            "name": name,
            "hostname": _section(out, "HOST") or name,
            "os": _section(out, "OS") or "N/A",
            "kernel": _section(out, "KERNEL") or "N/A",
            "cpu": _section(out, "CPU") or "N/A",
            "cpu_cores": _section(out, "CORES") or "N/A",
            "total_memory": _fmt_bytes(mem_raw) if mem_raw else "N/A",
            "storage_capacity": _fmt_bytes(disk_raw) if disk_raw else "N/A",
            "graphics": _section(out, "GPU") or "N/A",
            "architecture": _section(out, "ARCH") or "N/A",
            "connection_method": f"SSH ({ssh_alias})",
            "status": "Online"
        }

    except Exception as e:
        return {
            "name": name,
            "hostname": "N/A",
            "os": "N/A",
            "kernel": "N/A",
            "cpu": "N/A",
            "cpu_cores": "N/A",
            "total_memory": "N/A",
            "storage_capacity": "N/A",
            "graphics": "N/A",
            "architecture": "N/A",
            "connection_method": f"SSH ({ssh_alias})",
            "status": "Offline",
            "error": str(e)
        }


def get_all_inventory():
    from database import get_active_workstations
    workstations = get_active_workstations()
    return [
        get_workstation_inventory(ws["name"], ws["ssh_alias"])
        for ws in workstations
    ]
