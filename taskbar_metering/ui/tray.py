"""Tray controller: one tray icon per active sensor, the polling loop, menu, hotkey and IPC."""

import collections
import ctypes
import logging
import os
import sys
import threading
import time
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QSharedMemory, QTimer, Qt
from PySide6.QtGui import QAction, QFont, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import config, installer, ipc, metrics, netconfig, sensors
from . import network
from .companion import CompanionBar
from .dialogs import AboutDialog, SettingsDialog
from .flyout import FlyoutPanel
from .widgets import paint_gauge

logger = logging.getLogger(__name__)

HISTORY_LENGTH = 60          # samples kept per sensor for the sparklines
ALERT_COOLDOWN = 60.0        # seconds between two alerts for the same sensor
_ICON_SIZE = 32              # the notification area downscales; 32px keeps numerals crisp

_HOTKEY_ID = 0x4D54          # 'MT'
_WM_HOTKEY = 0x0312
_MOD_CONTROL, _MOD_SHIFT, _VK_M = 0x0002, 0x0004, 0x4D


class _HotkeyFilter(QAbstractNativeEventFilter):
    """Routes WM_HOTKEY to a callback (works without any focused window)."""

    def __init__(self, callback):
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == _WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                QTimer.singleShot(0, self._callback)
                return True, 0
        return False, 0


def render_sensor_icon(key, value, font_size):
    """Tray icon for one sensor: ring gauge with the rounded value inside."""
    meta = sensors.SENSORS[key]
    low, high = config.TRAY_FONT_RANGE
    scale = (max(low, min(high, font_size)) - low) / (high - low)  # 0..1

    pixmap = QPixmap(_ICON_SIZE, _ICON_SIZE)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    # A larger number setting trades ring padding for digit size within the fixed 32px slot.
    paint_gauge(
        painter, _ICON_SIZE, value, meta["max"], meta["color"],
        pad=max(1, 4 - int(scale * 3)),
        pen_width=2.0 + scale * 1.2,
        text_inset=max(2, 8 - int(scale * 6)),
        font_pt=min(28, font_size + 5),
    )
    painter.end()
    return QIcon(pixmap)


class MeterTray(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cfg = config.load_config()
        installer.migrate_legacy_admin_install(self.cfg)

        self._tray_icons = []        # [(sensor key, QSystemTrayIcon)]
        self._icon_state = {}        # sensor key -> what its icon currently shows
        self._history = {}           # sensor key -> deque of recent values
        self._values = {}
        self._alerted_at = {}
        self._paused = False
        self._dialog_open = False
        self._hotkey_filter = None

        self.menu = QMenu()
        self._build_menu()

        self.flyout = FlyoutPanel(self.open_settings)
        self.companion = CompanionBar(self.menu, self.flyout.toggle)

        self._ipc_server = QLocalServer(self)
        self._ipc_server.newConnection.connect(self._on_ipc_connection)
        QLocalServer.removeServer(config.APP_IPC_SERVER_NAME)
        self._ipc_server.listen(config.APP_IPC_SERVER_NAME)

        self._update_flow = network.UpdateFlow(
            quit_callback=self.quit_app,
            open_proxy_settings=self.open_proxy_dialog,
            parent=self,
        )

        # First run: fill in the proxy from the system settings. A PAC lookup can be slow,
        # so it runs off the UI thread and the result is picked up in poll().
        self._detected_proxy = None
        if self.cfg.get("proxy_auto_detect", True) and not self.cfg.get("proxy_url"):
            threading.Thread(target=self._detect_proxy, name="proxy-detect", daemon=True).start()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(self.cfg["poll_rate"] * 1000)

        self._rebuild_views()
        self._apply_hotkey()
        self.poll()

    # ------------------------------------------------------------------ menu
    def _build_menu(self):
        title = QAction(config.APP_NAME, self)
        font = QFont()
        font.setBold(True)
        title.setFont(font)
        title.setEnabled(False)
        self.menu.addAction(title)
        self.menu.addSeparator()

        def add(text, slot):
            action = QAction(text, self)
            action.triggered.connect(slot)
            self.menu.addAction(action)
            return action

        add("Open Dashboard", lambda: self.flyout.toggle())
        add("Settings...", self.open_settings)
        self.pause_action = add("Pause Monitoring", self._on_pause_toggled)
        self.pause_action.setCheckable(True)
        self.menu.addSeparator()
        add("Check for Updates...", self.check_for_updates)
        add("About...", self.open_about)
        self.menu.addSeparator()
        if installer.get_registered_install_info()["installed"]:
            add("Uninstall...", self.uninstall)
        add("Exit", self.quit_app)

    # ------------------------------------------------------------------ views
    def _active_keys(self):
        return sensors.known(self.cfg["active_sensors"])

    def _rebuild_views(self):
        """Recreate tray icons, flyout cards and companion labels from the current config."""
        active = self._active_keys()

        for _, icon in self._tray_icons:
            icon.hide()
            icon.deleteLater()
        self._tray_icons.clear()
        self._icon_state.clear()
        # Windows shows the most recently added icon leftmost, so add them in reverse to
        # get the configured left-to-right order. Always keep one icon so the menu is reachable.
        for key in reversed(active or ["cpu_usage"]):
            icon = QSystemTrayIcon(self)
            icon.activated.connect(self._on_tray_activated)
            icon.setContextMenu(self.menu)
            self._tray_icons.append((key, icon))

        self.flyout.rebuild(active)
        self.companion.rebuild(active, self.cfg["companion_compact_mode"], self.cfg["companion_font_size"])
        self.companion.setVisible(bool(self.cfg["show_companion_bar"]) and bool(active))
        self._refresh()
        for _, icon in self._tray_icons:
            icon.show()

    def _refresh(self):
        """Push the latest values to every view."""
        values = self._values
        self.flyout.update_metrics(values, self._history)
        self.companion.update_metrics(values)

        font_size = self.cfg["tray_icon_font_size"]
        for key, icon in self._tray_icons:
            value = None if self._paused else values.get(key)
            state = (None if value is None else int(round(value)), font_size, self._paused)
            if self._icon_state.get(key) == state:
                continue
            self._icon_state[key] = state
            icon.setIcon(render_sensor_icon(key, value, font_size))
            label = sensors.SENSORS[key]["label"]
            status = "monitoring paused" if self._paused else sensors.format_value(key, value, precise=True)
            icon.setToolTip(f"{config.APP_NAME}\n{label}: {status}")

    # ------------------------------------------------------------------ polling
    def poll(self):
        self._collect_detected_proxy()
        if self._paused:
            return

        snapshot = metrics.snapshot()
        new_sensors = sensors.sync_dynamic(snapshot)
        self._values = sensors.values(snapshot)
        for key, value in self._values.items():
            self._history.setdefault(key, collections.deque(maxlen=HISTORY_LENGTH)).append(value)

        if new_sensors:
            self._rebuild_views()  # a disk / DIMM was detected (e.g. HWiNFO just started)
        else:
            self._refresh()
        self._check_thresholds()

    def _check_thresholds(self):
        now = time.monotonic()
        for key, limit in self.cfg["thresholds"].items():
            value = self._values.get(key)
            if value is None or value <= limit:
                continue
            if now - self._alerted_at.get(key, -ALERT_COOLDOWN) < ALERT_COOLDOWN:
                continue
            self._alerted_at[key] = now
            meta = sensors.SENSORS.get(key, {})
            unit = meta.get("unit", "")
            message = f"{meta.get('label', key)}: {value:.0f}{unit}  (limit: {limit}{unit})"
            logger.warning("Threshold exceeded - %s", message)
            if self._tray_icons:
                self._tray_icons[0][1].showMessage(
                    "Threshold exceeded", message, QSystemTrayIcon.Warning, 6000)

    def _on_pause_toggled(self):
        self._paused = self.pause_action.isChecked()
        if self._paused:
            self._refresh()  # icons switch to "--"
        else:
            self.poll()

    # ------------------------------------------------------------------ settings
    def _modal(self, dialog):
        """Run a dialog; while one is open, further menu clicks are ignored."""
        self.flyout.hide()
        self._dialog_open = True
        try:
            return dialog.exec()
        finally:
            self._dialog_open = False

    def open_settings(self):
        if self._dialog_open:
            return
        dialog = SettingsDialog(
            self.cfg,
            can_launch_on_startup=installer.is_frozen(),
            open_proxy_settings=self.open_proxy_dialog,
        )
        if self._modal(dialog) != SettingsDialog.Accepted:
            return

        old = dict(self.cfg)
        new = dialog.values()
        if new["launch_on_startup"] is None:
            del new["launch_on_startup"]
        self.cfg.update(new)
        config.save_config(self.cfg)

        if self.cfg["launch_on_startup"] != old["launch_on_startup"]:
            info = installer.get_registered_install_info()
            exe_path = info["exe_path"] if info["installed"] else installer.current_executable()
            installer.register_startup(exe_path, self.cfg["launch_on_startup"])
        if self.cfg["thresholds"] != old["thresholds"]:
            self._alerted_at.clear()
        if self.cfg["hotkey_enabled"] != old["hotkey_enabled"]:
            self._apply_hotkey()
        self.timer.setInterval(self.cfg["poll_rate"] * 1000)
        self._rebuild_views()

    def open_proxy_dialog(self, parent=None):
        """Returns True when the settings were saved."""
        self.flyout.hide()
        self._detected_proxy = None  # the user is taking over
        return network.edit_proxy_settings(self.cfg, parent)

    def open_about(self):
        if not self._dialog_open:
            self._modal(AboutDialog())

    def check_for_updates(self):
        self.flyout.hide()
        self._update_flow.start()

    def uninstall(self):
        if self._dialog_open:
            return
        self.flyout.hide()
        if installer.uninstall(stop_running_instance=False):
            self.quit_app()

    # ------------------------------------------------------------------ proxy auto-detect
    def _detect_proxy(self):
        self._detected_proxy = netconfig.detect_proxy_values()

    def _collect_detected_proxy(self):
        detected, self._detected_proxy = self._detected_proxy, None
        if detected and detected[0] and not self.cfg.get("proxy_url"):
            self.cfg["proxy_url"], self.cfg["proxy_port"] = detected
            config.save_config(self.cfg)
            logger.info("Detected system proxy %s:%s", *detected)

    # ------------------------------------------------------------------ tray / hotkey / IPC
    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.flyout.toggle()

    def _apply_hotkey(self):
        """Register or unregister Ctrl+Shift+M according to the config."""
        if os.name != "nt":
            return
        self._unregister_hotkey()
        if not self.cfg["hotkey_enabled"]:
            return
        if ctypes.windll.user32.RegisterHotKey(None, _HOTKEY_ID, _MOD_CONTROL | _MOD_SHIFT, _VK_M):
            self._hotkey_filter = _HotkeyFilter(self.flyout.toggle)
            QApplication.instance().installNativeEventFilter(self._hotkey_filter)
        else:
            logger.warning("Could not register the Ctrl+Shift+M hotkey (already in use?)")

    def _unregister_hotkey(self):
        if self._hotkey_filter is not None:
            ctypes.windll.user32.UnregisterHotKey(None, _HOTKEY_ID)
            QApplication.instance().removeNativeEventFilter(self._hotkey_filter)
            self._hotkey_filter = None

    def _on_ipc_connection(self):
        while self._ipc_server.hasPendingConnections():
            socket = self._ipc_server.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._handle_ipc(s))
            socket.disconnected.connect(socket.deleteLater)

    def _handle_ipc(self, socket):
        text = bytes(socket.readAll()).decode("utf-8", errors="ignore")
        for command in text.upper().split():
            if command in ("EXIT", "UNINSTALL"):
                QTimer.singleShot(0, self.quit_app)
            elif command in ("SHOW", "TOGGLE"):
                QTimer.singleShot(0, self.flyout.toggle)
        socket.write(b"OK\n")
        socket.flush()
        socket.disconnectFromServer()

    def quit_app(self):
        self.timer.stop()
        self._unregister_hotkey()
        for _, icon in self._tray_icons:
            icon.hide()
        self.companion.hide()
        self.flyout.hide()
        self._ipc_server.close()
        metrics.cleanup()
        QApplication.quit()


def run_app():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    singleton = QSharedMemory("TaskbarMeteringSingleton")
    if not singleton.create(1):
        ipc.send_command("SHOW")  # already running: just bring up its dashboard
        return 0
    app.singleton_lock = singleton

    app.tray = MeterTray()
    return app.exec()
