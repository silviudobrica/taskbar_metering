# Changelog

## 1.4.0 — 2026-12-12

### Removed
- **Administrator mode.** It existed for the WMI temperature queries that 1.3.0 replaced with
  HWiNFO; nothing in the app needs elevation any more. The elevated logon task, the
  "install as administrator" prompt and *Repair as Admin* are gone. Existing administrator
  installs are converted to normal per-user installs the next time the app starts elevated
  (which the old logon task does).
- "Installing" a source checkout (copying `.py` files to `%LOCALAPPDATA%`). `python main.py`
  now starts the tray app directly; installing is for the packaged exe.
- Redundant size controls: the `+ / -` menu entries, the `Ctrl +/-` dashboard shortcuts and
  the shortcut legend. Sizes are set in Settings.
- The "cached / live sample" freshness indicators — temperatures are now read on every refresh.
- Speculative HWiNFO shared-memory layouts that no HWiNFO version produces.
- Migration of pre-1.1 `disk_usage` / `disk_temp` / `ram_temp` config keys.

### Changed
- **One Settings dialog** replaces *Configure Sensors & Order*, *Alert Thresholds* and six
  tray submenus/toggles. The tray menu is down from ~20 entries to 8. The global hotkey can
  now be switched off there too.
- Dashboard: sized to the number of sensors, shows min / max of the recent history per sensor,
  and no longer reopens itself when you click the tray icon to close it.
- Disk sensors are labelled "Activity" (they always measured busy time, not used space).
- Temperatures refresh at the polling interval instead of every 10–20 s.
- Disk and RAM sensors are picked up whenever they appear. Previously, if HWiNFO or the disk
  probe was not ready when the app started (typical at logon), they stayed missing until restart.
- Updates are verified against the release's SHA-256 checksum before being installed.
- *Repair* re-creates the startup entry, shortcut and uninstall registration, and becomes
  *Install Version x.y.z* when a newer exe is run next to an older install.
- Uninstall works for installs outside `%LOCALAPPDATA%`.
- Source moved into the `taskbar_metering` package; `tray_app.py` split into focused modules.

### Fixed
- The UI could freeze for up to 2 s per refresh when the disk probe had died.
- Right-clicking the companion bar opened the menu twice.
- HWiNFO's "shared memory disabled" state (e.g. the 12-hour limit of the free version) left
  stale temperatures on screen; they now show N/A.
- Every Windows message allocated a new ctypes structure type in the hotkey filter.
- A hand-edited `config.json` with wrong value types could crash the app; the file is now
  validated on load and written atomically.
- Saving the sensor list while HWiNFO was closed dropped the (undetected) temperature sensors.

### Added
- Unit tests and a CI workflow that runs them on Windows.

## 1.3.1 — 2026-12-08

- *Check for Updates* in the tray menu and installer, offering upgrade or reinstall.
- Proxy support for update checks: auto-detection (PAC, Windows proxy, environment),
  manual host/port and an optional CA certificate bundle.
- Updater no longer kills its own process before downloading; a helper script swaps the exe.
- Uninstall keeps settings and asks for confirmation once.
- GitHub Actions release workflow (tag `v*` → build → release with checksum).

## 1.3.0 — 2026-06-26

- All temperatures (CPU, disk, RAM DIMM) now come from HWiNFO shared memory
  (`Global\HWiNFO_SENS_SM2`). **HWiNFO with Shared Memory Support is required for temperatures.**
- Removed the WMI / PowerShell temperature queries and the `pywin32` / `wmi` dependencies.
- CPU temperature prefers motherboard PECI sensors, then Tctl/Tdie.

## 1.2.0 — 2026-06-26

- Self-update from GitHub releases, About dialog.
- Add/Remove Programs entry, improved installer with repair / uninstall.
- Optional administrator mode (removed again after 1.3.1).

## 1.1.0

- More robust CPU and disk temperature detection, log file in
  `%LOCALAPPDATA%\TaskbarMetering\logs\app.log`.

## 1.0.0 — 2026-06-01

- Initial release: tray gauges, dashboard flyout with sparklines, companion bar, alert
  thresholds, global hotkey, installer.
