"""Persistent settings, stored as config.json in %LOCALAPPDATA%\\TaskbarMetering."""

import json
import logging
import os

APP_NAME = "Taskbar Metering"
APP_VERSION = "1.4.0"
APP_IPC_SERVER_NAME = "TaskbarMeteringIPC"
EXE_NAME = "taskbar_meter.exe"
GITHUB_URL = "https://github.com/silviudobrica/taskbar_metering"

POLL_RATES = (1, 2, 5, 10, 30)  # seconds
TRAY_FONT_RANGE = (8, 24)
COMPANION_FONT_RANGE = (8, 18)

DEFAULT_CONFIG = {
    "active_sensors": ["cpu_usage", "ram_usage"],
    "poll_rate": 5,  # seconds
    "launch_on_startup": True,
    "show_companion_bar": True,
    "companion_compact_mode": False,
    "tray_icon_font_size": 10,
    "companion_font_size": 11,
    "thresholds": {},
    "hotkey_enabled": True,
    # Network (update checks): empty proxy = Windows system proxy / direct connection
    "proxy_url": "",
    "proxy_port": "",
    "proxy_auto_detect": True,
    "ca_bundle_path": "",
}

logger = logging.getLogger(__name__)


def get_config_dir():
    appdata = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    config_dir = os.path.join(appdata, "TaskbarMetering")
    os.makedirs(config_dir, exist_ok=True)
    return config_dir


def get_config_path():
    return os.path.join(get_config_dir(), "config.json")


def get_log_dir():
    log_dir = os.path.join(get_config_dir(), "logs")
    os.makedirs(log_dir, exist_ok=True)
    return log_dir


def _clamped_int(value, default, low, high):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def sanitize(cfg):
    """Coerce a (possibly hand-edited) config dict into something the app can rely on."""
    d = DEFAULT_CONFIG

    active = cfg.get("active_sensors")
    if not isinstance(active, list):
        active = list(d["active_sensors"])
    cfg["active_sensors"] = list(dict.fromkeys(k for k in active if isinstance(k, str)))

    cfg["poll_rate"] = _clamped_int(cfg.get("poll_rate"), d["poll_rate"], 1, 3600)
    cfg["tray_icon_font_size"] = _clamped_int(
        cfg.get("tray_icon_font_size"), d["tray_icon_font_size"], *TRAY_FONT_RANGE)
    cfg["companion_font_size"] = _clamped_int(
        cfg.get("companion_font_size"), d["companion_font_size"], *COMPANION_FONT_RANGE)

    thresholds = cfg.get("thresholds")
    clean = {}
    if isinstance(thresholds, dict):
        for key, limit in thresholds.items():
            try:
                limit = float(limit)
            except (TypeError, ValueError):
                continue
            if limit > 0:
                clean[str(key)] = int(limit) if limit.is_integer() else limit
    cfg["thresholds"] = clean
    return cfg


def load_config():
    merged = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
    try:
        with open(get_config_path(), "r", encoding="utf-8") as f:
            stored = json.load(f)
        if isinstance(stored, dict):
            merged.update(stored)
    except FileNotFoundError:
        pass
    except Exception as e:
        logger.warning("Could not read config, using defaults: %s", e)
    return sanitize(merged)


def save_config(cfg):
    path = get_config_path()
    tmp_path = path + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=4)
        os.replace(tmp_path, path)  # atomic: a crash never leaves a half-written config
        return True
    except Exception as e:
        logger.error("Could not save config: %s", e)
        return False
