# test/test_system_info.py
import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.data_management.system_info import SystemInfo


def test_system_info_returns_required_fields():
    si = SystemInfo()
    info = si.get_system_info()

    required_top_level = [
        "os", "identifiers", "cpu", "memory", "disk", "motherboard",
        "bios", "gpu", "network_interfaces", "connection", "time", "python",
    ]
    for field in required_top_level:
        assert field in info, "Missing top-level field: " + field

    assert "hostname" in info["identifiers"]
    assert "node_uuid" in info["identifiers"]
    assert "machine_uuid" in info["identifiers"]
    assert "physical_cores" in info["cpu"]
    assert "logical_cores" in info["cpu"]
    assert "total_gb" in info["memory"]
    assert isinstance(info["network_interfaces"], list)
    assert "local_time" in info["time"]

    fingerprint = si.get_fingerprint_fields()
    fp_required = [
        "hostname", "node_uuid", "machine_uuid", "os_platform", "os_machine",
        "cpu_brand", "memory_total_gb", "mac_addresses", "gpu",
    ]
    for field in fp_required:
        assert field in fingerprint, "Missing fingerprint field: " + field


if __name__ == "__main__":
    test_system_info_returns_required_fields()
    print("All tests passed")
    si = SystemInfo()
    print(json.dumps(si.get_system_info(), indent=2, default=str))
