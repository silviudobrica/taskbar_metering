<img src="assets/taskbar_metering_icon.png" width="72" align="right" alt="">

# Taskbar Metering

A lightweight Windows tray application that shows live hardware metrics next to the taskbar
clock: one small ring gauge per sensor, a dashboard flyout with history, and an optional text
bar. Built with Python and PySide6.

## Features

- **Tray gauges** — one icon per sensor, in the order you choose; hover for the exact value.
- **Dashboard** — click a tray icon (or press `Ctrl + Shift + M` anywhere) for a panel with a
  gauge, the min / max and a sparkline of the last 60 samples for every active sensor.
- **Companion bar** — optional compact strip above the clock with the values as text.
- **Alerts** — per-sensor limits; a notification fires (at most once a minute per sensor)
  when a value exceeds its limit.
- **Self-update** — *Check for Updates* downloads the latest GitHub release, verifies its
  SHA-256 checksum and restarts. Works behind proxies (auto-detected or manual, optional CA bundle).
- **No admin rights** — installs per user; nothing runs elevated.

### Sensors

| Sensor | Source |
|---|---|
| CPU usage, RAM usage | `psutil` |
| GPU usage, GPU temperature | NVML — NVIDIA only |
| Disk activity (% busy), per physical disk | Windows performance counters |
| CPU temperature, disk temperatures, RAM DIMM temperatures | [HWiNFO](https://www.hwinfo.com/) shared memory |

Temperature sensors need **HWiNFO running with *Shared Memory Support* enabled**
(a checkbox in the HWiNFO settings). Without it they show `N/A`; they appear on their own once
HWiNFO is started. Note that the free version of HWiNFO switches shared memory off after
12 hours.

## Install

Download `taskbar_meter.exe` from the [latest release](https://github.com/silviudobrica/taskbar_metering/releases/latest)
and run it. The setup window lets you pick a folder (default `%LOCALAPPDATA%\TaskbarMetering`)
and whether to start with Windows, or just *Run Without Installing*.

Installing copies the exe and creates a startup entry, a Start Menu shortcut and an entry in
*Settings → Apps*. Running the exe again later opens a small window to launch, repair, update
or uninstall it.

**Uninstall** from *Settings → Apps*, from the tray menu, or with `taskbar_meter.exe --uninstall`.
Settings and logs in `%LOCALAPPDATA%\TaskbarMetering` are kept.

## Usage

Right-click any tray icon (or the companion bar):

| Menu entry | |
|---|---|
| Open Dashboard | Same as left-clicking an icon |
| Settings... | Sensors, their order and alert limits; refresh interval, text sizes, companion bar, startup, hotkey, proxy |
| Pause Monitoring | Stop polling until unticked |
| Check for Updates... | Upgrade to (or reinstall) the latest release |
| Uninstall... / Exit | |

### Command line

| Flag | |
|---|---|
| *(none)* | Packaged exe: open the install / manage window. From source: start the tray app |
| `--run` | Start the tray app |
| `--install` | Open the install / manage window |
| `--uninstall` | Uninstall |
| `--version` | Print the version |

### Configuration file

Everything in Settings is stored in `%LOCALAPPDATA%\TaskbarMetering\config.json`; the log is in
`logs\app.log` next to it.

| Key | Default | |
|---|---|---|
| `active_sensors` | `["cpu_usage", "ram_usage"]` | Enabled sensors, in tray order |
| `thresholds` | `{}` | Alert limits, e.g. `{"cpu_usage": 90}` |
| `poll_rate` | `5` | Refresh interval in seconds |
| `tray_icon_font_size` | `10` | Size of the number in the tray gauges (8–24) |
| `show_companion_bar` | `true` | |
| `companion_compact_mode` | `false` | Companion bar shows only the first 3 sensors |
| `companion_font_size` | `11` | 8–18 |
| `launch_on_startup` | `true` | |
| `hotkey_enabled` | `true` | `Ctrl + Shift + M` |
| `proxy_url`, `proxy_port` | `""` | Empty = Windows system proxy / direct |
| `proxy_auto_detect` | `true` | Fill in the proxy from the system settings when empty |
| `ca_bundle_path` | `""` | Extra CA certificates (PEM) for TLS-inspecting proxies |

## Development

Requires Windows 10 / 11 and Python 3.10+.

```powershell
git clone https://github.com/silviudobrica/taskbar_metering.git
cd taskbar_metering
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

python main.py          # run the tray app
python -m pytest        # run the tests
```

### Project structure

```
main.py                     Entry point (and PyInstaller target)
taskbar_metering/
├── app.py                  CLI arguments, logging, dispatch
├── config.py               Settings file, defaults, APP_VERSION
├── metrics.py              Collectors: CPU, RAM, GPU, disk activity, temperature selection
├── hwinfo.py               HWiNFO shared-memory reader
├── sensors.py              Sensor registry (labels, colours, runtime-detected disks / DIMMs)
├── installer.py            Install / uninstall: registry, shortcut, startup entry
├── updater.py              GitHub release check, download, checksum, exe swap
├── netconfig.py            Proxy detection, proxy / CA-bundle aware HTTP
├── ipc.py                  Single-instance messaging
└── ui/
    ├── tray.py             Tray icons, polling loop, menu, hotkey
    ├── flyout.py           Dashboard panel
    ├── companion.py        Companion bar
    ├── dialogs.py          Settings and About
    ├── installer_window.py Install / manage window
    ├── network.py          Proxy dialog and update flow
    ├── taskbar.py          Taskbar position lookup
    ├── widgets.py          Ring gauge and sparkline painting
    └── theme.py            Shared colours and stylesheet
tests/                      Unit tests (pure logic; run on any OS)
assets/                     Application icon
scripts/create_icon.py      Regenerates the icon
build.bat                   PyInstaller build
.github/workflows/          CI (tests) and tag-triggered release
```

### Building

```powershell
pip install -r requirements-build.txt
.\build.bat             # -> dist\taskbar_meter.exe (single file)
```

### Releasing

Bump `APP_VERSION` in `taskbar_metering/config.py`, update `CHANGELOG.md`, then tag:

```powershell
git tag v1.4.0
git push origin v1.4.0
```

The release workflow stamps the version from the tag (`vMAJOR.MINOR.PATCH`), runs the tests,
builds `taskbar_meter.exe`, and publishes a GitHub release with the exe and its SHA-256
checksum — the two assets the in-app updater looks for.

## License

[Apache License 2.0](LICENSE)
