# utils/data_management/system_info.py
# Collects device information fields useful for device fingerprinting.
# Includes stable hardware identifiers where available across Windows, Linux, and macOS.

import platform
import os
import sys
import socket
import uuid
import subprocess
from datetime import datetime

import psutil

try:
    import GPUtil
except Exception:
    GPUtil = None

try:
    import cpuinfo
except Exception:
    cpuinfo = None

try:
    import requests
except Exception:
    requests = None


class SystemInfo:
    def __init__(self):
        self.data = {}
        self.system = platform.system()
        self._collect_os()
        self._collect_identifiers()
        self._collect_cpu()
        self._collect_memory()
        self._collect_disk()
        self._collect_motherboard()
        self._collect_bios()
        self._collect_gpu()
        self._collect_network()
        self._collect_connection()
        self._collect_time()
        self._collect_python()

    def _run_cmd(self, cmd):
        try:
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=10)
            return result.stdout.strip()
        except Exception:
            return ""

    def _collect_os(self):
        self.data["os"] = {
            "system": self.system,
            "release": platform.release(),
            "version": platform.version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "architecture": platform.architecture()[0],
        }

    def _collect_identifiers(self):
        self.data["identifiers"] = {
            "hostname": socket.gethostname(),
            "node_uuid": str(uuid.getnode()),
            "machine_uuid": self._get_machine_uuid(),
        }

    def _get_machine_uuid(self):
        if self.system == "Windows":
            out = self._run_cmd("wmic csproduct get uuid")
            lines = [line.strip() for line in out.splitlines() if line.strip() and "UUID" not in line]
            return lines[0] if lines else ""
        if self.system == "Linux":
            for path in ["/etc/machine-id", "/var/lib/dbus/machine-id"]:
                if os.path.exists(path):
                    try:
                        with open(path, "r") as f:
                            return f.read().strip()
                    except Exception:
                        pass
            return ""
        if self.system == "Darwin":
            out = self._run_cmd('ioreg -rd1 -c IOPlatformExpertDevice | grep -i "IOPlatformUUID"')
            # ioreg output looks like:  "IOPlatformUUID" = "XXXX-XXXX-..."
            if "=" in out:
                return out.split("=", 1)[1].strip().strip('"')
            return out
        return ""

    def _collect_cpu(self):
        cpu = {
            "physical_cores": psutil.cpu_count(logical=False),
            "logical_cores": psutil.cpu_count(logical=True),
            "frequency_mhz": str(psutil.cpu_freq().current) if psutil.cpu_freq() else "",
        }
        if cpuinfo:
            try:
                info = cpuinfo.get_cpu_info()
                cpu["brand_raw"] = info.get("brand_raw", "")
                cpu["arch"] = info.get("arch", "")
                cpu["flags"] = info.get("flags", [])
            except Exception:
                cpu["brand_raw"] = ""
        else:
            cpu["brand_raw"] = ""

        if self.system == "Windows":
            out = self._run_cmd("wmic cpu get ProcessorId")
            lines = [line.strip() for line in out.splitlines() if line.strip() and "ProcessorId" not in line]
            cpu["processor_id"] = lines[0] if lines else ""
        elif self.system == "Linux":
            out = self._run_cmd("cat /proc/cpuinfo | grep -i 'serial' | head -1")
            cpu["processor_id"] = out.split(":")[-1].strip() if ":" in out else ""
        elif self.system == "Darwin":
            out = self._run_cmd("sysctl -n machdep.cpu.brand_string")
            cpu["processor_id"] = out
        else:
            cpu["processor_id"] = ""
        self.data["cpu"] = cpu

    def _collect_memory(self):
        mem = psutil.virtual_memory()
        self.data["memory"] = {
            "total_gb": round(mem.total / (1024 ** 3), 2),
            "available_gb": round(mem.available / (1024 ** 3), 2),
        }

    def _collect_disk(self):
        disks = []
        for part in psutil.disk_partitions(all=False):
            try:
                usage = psutil.disk_usage(part.mountpoint)
                disks.append({
                    "device": part.device,
                    "mountpoint": part.mountpoint,
                    "fstype": part.fstype,
                    "total_gb": round(usage.total / (1024 ** 3), 2),
                })
            except Exception:
                continue
        self.data["disk"] = disks

        if self.system == "Windows":
            self.data["disk_serial_raw"] = self._run_cmd("wmic diskdrive get Model,SerialNumber,Size")
        elif self.system == "Linux":
            self.data["disk_serial_raw"] = self._run_cmd("lsblk -d -o NAME,SERIAL,SIZE 2>/dev/null || echo 'lsblk not available'")
        elif self.system == "Darwin":
            self.data["disk_serial_raw"] = self._run_cmd("system_profiler SPSerialATADataType SPNVMeDataType 2>/dev/null | grep -i 'serial' || echo 'system_profiler not available'")
        else:
            self.data["disk_serial_raw"] = ""

    def _collect_motherboard(self):
        if self.system == "Windows":
            self.data["motherboard"] = self._run_cmd("wmic baseboard get Manufacturer,Product,SerialNumber,Version")
        elif self.system == "Linux":
            self.data["motherboard"] = self._run_cmd("dmidecode -t baseboard 2>/dev/null || echo 'dmidecode not available or no permission'")
        elif self.system == "Darwin":
            self.data["motherboard"] = self._run_cmd("system_profiler SPHardwareDataType 2>/dev/null || echo 'system_profiler not available'")
        else:
            self.data["motherboard"] = ""

    def _collect_bios(self):
        if self.system == "Windows":
            self.data["bios"] = self._run_cmd("wmic bios get Manufacturer,Name,SerialNumber,Version,ReleaseDate")
        elif self.system == "Linux":
            self.data["bios"] = self._run_cmd("dmidecode -t bios 2>/dev/null || echo 'dmidecode not available or no permission'")
        elif self.system == "Darwin":
            self.data["bios"] = self._run_cmd("ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | grep -i 'rom' || echo 'ioreg not available'")
        else:
            self.data["bios"] = ""

    def _collect_gpu(self):
        gpus = []
        if GPUtil:
            try:
                for g in GPUtil.getGPUs():
                    gpus.append({
                        "id": g.id,
                        "name": g.name,
                        "uuid": getattr(g, "uuid", ""),
                        "memory_total_mb": g.memoryTotal,
                        "memory_free_mb": g.memoryFree,
                        "memory_used_mb": g.memoryUsed,
                        "driver": g.driver,
                        "temperature": g.temperature,
                    })
            except Exception as e:
                gpus.append({"error": str(e)})
        if not gpus:
            gpus.append({"gpu": "NO GPU FOUND ON DEVICE"})
        self.data["gpu"] = gpus

    def _collect_network(self):
        interfaces = []
        for name, addrs in psutil.net_if_addrs().items():
            for addr in addrs:
                if addr.family == socket.AF_LINK:
                    interfaces.append({
                        "interface": name,
                        "mac": addr.address,
                    })
        self.data["network_interfaces"] = interfaces
        try:
            self.data["local_ip"] = socket.gethostbyname(socket.gethostname())
        except Exception:
            self.data["local_ip"] = ""

    def _collect_connection(self):
        if requests:
            try:
                r = requests.get("https://ipinfo.io/json", timeout=5)
                data = r.json()
                self.data["connection"] = {
                    "public_ip": data.get("ip"),
                    "city": data.get("city"),
                    "region": data.get("region"),
                    "country": data.get("country"),
                    "isp": data.get("org"),
                    "timezone": data.get("timezone"),
                }
            except Exception as e:
                self.data["connection"] = {"error": str(e)}
        else:
            self.data["connection"] = {"error": "requests not installed"}

    def _collect_time(self):
        now = datetime.now()
        boot = datetime.fromtimestamp(psutil.boot_time())
        self.data["time"] = {
            "local_time": now.isoformat(),
            "local_timezone": now.astimezone().tzname(),
            "utc_offset_str": str(now.astimezone().utcoffset()),
            "timestamp": now.timestamp(),
            "boot_time": boot.isoformat(),
            "uptime_hours": round((datetime.now() - boot).total_seconds() / 3600, 2),
        }

    def _collect_python(self):
        self.data["python"] = {
            "version": sys.version,
            "executable": sys.executable,
        }

    def get_system_info(self):
        return self.data

    def get_fingerprint_fields(self):
        stable = {}
        stable["hostname"] = self.data.get("identifiers", {}).get("hostname", "")
        stable["node_uuid"] = self.data.get("identifiers", {}).get("node_uuid", "")
        stable["machine_uuid"] = self.data.get("identifiers", {}).get("machine_uuid", "")
        stable["os_platform"] = self.data.get("os", {}).get("platform", "")
        stable["os_machine"] = self.data.get("os", {}).get("machine", "")
        stable["os_processor"] = self.data.get("os", {}).get("processor", "")
        stable["cpu_brand"] = self.data.get("cpu", {}).get("brand_raw", "")
        stable["cpu_processor_id"] = self.data.get("cpu", {}).get("processor_id", "")
        stable["cpu_physical_cores"] = self.data.get("cpu", {}).get("physical_cores", "")
        stable["cpu_logical_cores"] = self.data.get("cpu", {}).get("logical_cores", "")
        stable["memory_total_gb"] = self.data.get("memory", {}).get("total_gb", "")
        stable["motherboard"] = self.data.get("motherboard", "")
        stable["bios"] = self.data.get("bios", "")
        stable["disk_serial_raw"] = self.data.get("disk_serial_raw", "")
        stable["mac_addresses"] = [item.get("mac", "") for item in self.data.get("network_interfaces", []) if item.get("mac")]
        stable["gpu"] = self.data.get("gpu", [])
        return stable


if __name__ == "__main__":
    import json
    from rich.console import Console
    console = Console()
    si = SystemInfo()
    console.print(json.dumps(si.get_system_info(), indent=2, default=str))
