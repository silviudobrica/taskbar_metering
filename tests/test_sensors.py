from taskbar_metering import sensors


def snapshot(disks=(), ram=()):
    return {"cpu_usage": 10.0, "cpu_temp": None, "ram_usage": 50.0, "gpu_usage": None, "gpu_temp": None,
            "disks": list(disks), "ram_temps": list(ram)}


def test_dynamic_sensors_register_once(monkeypatch):
    monkeypatch.setattr(sensors, "SENSORS", dict(sensors._STATIC))
    snap = snapshot(disks=[{"device": "0 C: D:", "percent": 4.0, "temp": 41.0}],
                    ram=[{"label": "DIMM #1", "temp": 38.0}])
    assert sensors.sync_dynamic(snapshot()) is False
    assert sensors.sync_dynamic(snap) is True
    assert sensors.sync_dynamic(snap) is False
    assert {"disk_usage_0_c_d", "disk_temp_0_c_d", "ram_temp_1"} <= set(sensors.SENSORS)

    values = sensors.values(snap)
    assert values["disk_usage_0_c_d"] == 4.0 and values["disk_temp_0_c_d"] == 41.0
    assert values["ram_temp_1"] == 38.0 and values["cpu_temp"] is None

    assert sensors.known(["ram_temp_1", "gone", "cpu_usage"]) == ["ram_temp_1", "cpu_usage"]
    assert sensors.format_value("cpu_usage", 12.34) == "12%"
    assert sensors.format_value("ram_temp_1", 38.25, precise=True) == "38.2°C"
    assert sensors.format_value("cpu_temp", None) == "N/A"
