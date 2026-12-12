import json

from taskbar_metering import config


def test_defaults_and_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    cfg = config.load_config()
    assert cfg == config.DEFAULT_CONFIG
    cfg["poll_rate"] = 10
    cfg["thresholds"] = {"cpu_usage": 90}
    assert config.save_config(cfg)
    assert config.load_config() == cfg
    assert cfg is not config.DEFAULT_CONFIG and config.DEFAULT_CONFIG["poll_rate"] == 5


def test_hand_edited_values_are_sanitized(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with open(config.get_config_path(), "w") as f:
        json.dump({"poll_rate": "fast", "tray_icon_font_size": 99, "active_sensors": "cpu_usage",
                   "thresholds": {"cpu_usage": "85", "ram_usage": 0, "gpu_temp": "hot"},
                   "run_as_admin": True}, f)
    cfg = config.load_config()
    assert cfg["poll_rate"] == 5
    assert cfg["tray_icon_font_size"] == 24
    assert cfg["active_sensors"] == ["cpu_usage", "ram_usage"]
    assert cfg["thresholds"] == {"cpu_usage": 85}
    assert cfg["run_as_admin"] is True  # unknown / legacy keys are preserved


def test_corrupt_file_falls_back_to_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with open(config.get_config_path(), "w") as f:
        f.write("{not json")
    assert config.load_config() == config.DEFAULT_CONFIG
