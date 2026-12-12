"""
Sensor registry: display metadata for every sensor the UI can show.

CPU / RAM / GPU sensors are static. Disk and RAM-DIMM sensors are discovered at runtime
from metric snapshots (they can show up late, e.g. when HWiNFO starts after this app),
and stay registered for the rest of the session.
"""

_STATIC = {
    "cpu_usage": {"label": "CPU Usage", "short": "CPU", "color": "#00E676", "unit": "%", "max": 100},
    "cpu_temp": {"label": "CPU Temperature", "short": "CPU°", "color": "#FF5252", "unit": "°C", "max": 100},
    "ram_usage": {"label": "RAM Usage", "short": "RAM", "color": "#2979FF", "unit": "%", "max": 100},
    "gpu_usage": {"label": "GPU Usage", "short": "GPU", "color": "#AA00FF", "unit": "%", "max": 100},
    "gpu_temp": {"label": "GPU Temperature", "short": "GPU°", "color": "#FF1744", "unit": "°C", "max": 100},
}

_DISK_ACTIVITY_COLORS = ("#00B0FF", "#FFD600", "#AA00FF")
_DISK_TEMP_COLORS = ("#FFD600", "#FF1744", "#FF5252")
_RAM_TEMP_COLORS = ("#26C6DA", "#29B6F6")

SENSORS = dict(_STATIC)  # key -> metadata, in display order


def _disk_keys(device):
    clean = device.lower().replace(":", "").replace(" ", "_")
    return f"disk_usage_{clean}", f"disk_temp_{clean}"


def sync_dynamic(snapshot):
    """Register sensors for newly seen disks / DIMMs. Returns True if any were added."""
    added = False
    for d in snapshot["disks"]:
        device = d["device"]
        usage_key, temp_key = _disk_keys(device)
        if usage_key in SENSORS:
            continue
        n = sum(1 for k in SENSORS if k.startswith("disk_usage_"))
        SENSORS[usage_key] = {
            "label": f"Disk {device} Activity", "short": f"Dsk {device}",
            "color": _DISK_ACTIVITY_COLORS[min(n, 2)], "unit": "%", "max": 100,
        }
        SENSORS[temp_key] = {
            "label": f"Disk {device} Temperature", "short": f"Tmp {device}",
            "color": _DISK_TEMP_COLORS[min(n, 2)], "unit": "°C", "max": 80,
        }
        added = True

    for i, r in enumerate(snapshot["ram_temps"]):
        key = f"ram_temp_{i + 1}"
        if key in SENSORS:
            continue
        SENSORS[key] = {
            "label": f"RAM {r['label']} Temperature", "short": f"R{i + 1}°",
            "color": _RAM_TEMP_COLORS[i % 2], "unit": "°C", "max": 100,
        }
        added = True
    return added


def values(snapshot):
    """Flatten a metrics snapshot into {sensor key: value or None}."""
    out = {key: snapshot[key] for key in _STATIC}
    for d in snapshot["disks"]:
        usage_key, temp_key = _disk_keys(d["device"])
        out[usage_key] = d["percent"]
        out[temp_key] = d["temp"]
    for i, r in enumerate(snapshot["ram_temps"]):
        out[f"ram_temp_{i + 1}"] = r["temp"]
    return out


def known(keys):
    """The subset of `keys` that is currently registered, order preserved."""
    return [k for k in keys if k in SENSORS]


def format_value(key, value, precise=False):
    if value is None:
        return "N/A"
    unit = SENSORS[key]["unit"] if key in SENSORS else ""
    return f"{value:.1f}{unit}" if precise else f"{value:.0f}{unit}"
