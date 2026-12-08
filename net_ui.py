"""
Shared network UI used by both the tray app and the installer:
  * ProxySettingsDialog - proxy host/port (with auto-detect) and CA certificate bundle
  * UpdateFlow          - non-blocking "check for updates" -> upgrade / reinstall prompt
"""

import threading

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QProgressDialog, QPushButton,
                               QVBoxLayout)

import config
import netconfig
import updater

PROXY_KEYS = ("proxy_url", "proxy_port", "ca_bundle_path", "proxy_auto_detect")

_DIALOG_STYLE = """
    QDialog { background-color: #121214; color: #ECEFF1; font-family: 'Segoe UI'; }
    QLabel { color: #ECEFF1; font-size: 12px; }
    QLabel#Section { color: #2979FF; font-size: 11px; font-weight: bold; }
    QLabel#Desc { color: #90A4AE; font-size: 11px; }
    QLineEdit {
        background-color: #1A1A1E; border: 1px solid #2D2D35; border-radius: 5px;
        padding: 6px 10px; font-size: 12px; color: #FFFFFF;
    }
    QLineEdit:focus { border: 1px solid #2979FF; }
    QCheckBox { color: #ECEFF1; font-size: 12px; spacing: 8px; }
    QPushButton { font-size: 12px; font-weight: bold; border-radius: 5px; padding: 7px 14px; }
    QPushButton#PrimaryBtn { background-color: #2979FF; color: white; border: none; }
    QPushButton#PrimaryBtn:hover { background-color: #448AFF; }
    QPushButton#SecondaryBtn { background-color: #1A1A1E; border: 1px solid #2D2D35; color: #B0BEC5; }
    QPushButton#SecondaryBtn:hover { background-color: #2D2D35; color: #FFFFFF; }
"""


class ProxySettingsDialog(QDialog):
    """Edits the proxy / CA bundle keys of a config dict. Call values() after exec()."""

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Network / Proxy Settings")
        self.setFixedSize(480, 360)
        self.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowCloseButtonHint)
        self.setStyleSheet(_DIALOG_STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(8)

        desc = QLabel(
            "Used when checking for and downloading updates. Leave the proxy empty to use "
            "the Windows system proxy (or a direct connection)."
        )
        desc.setObjectName("Desc")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        section = QLabel("PROXY")
        section.setObjectName("Section")
        layout.addWidget(section)

        proxy_row = QHBoxLayout()
        self.host_edit = QLineEdit(str(cfg.get("proxy_url", "") or ""))
        self.host_edit.setPlaceholderText("proxy.example.com")
        self.port_edit = QLineEdit(str(cfg.get("proxy_port", "") or ""))
        self.port_edit.setPlaceholderText("8080")
        self.port_edit.setFixedWidth(80)
        proxy_row.addWidget(QLabel("Host"))
        proxy_row.addWidget(self.host_edit, 1)
        proxy_row.addWidget(QLabel("Port"))
        proxy_row.addWidget(self.port_edit)
        layout.addLayout(proxy_row)

        detect_row = QHBoxLayout()
        self.detect_btn = QPushButton("Auto-Detect Proxy")
        self.detect_btn.setObjectName("SecondaryBtn")
        self.detect_btn.clicked.connect(self._auto_detect)
        self.auto_check = QCheckBox("Detect automatically at startup when empty")
        self.auto_check.setChecked(bool(cfg.get("proxy_auto_detect", True)))
        detect_row.addWidget(self.detect_btn)
        detect_row.addWidget(self.auto_check, 1)
        layout.addLayout(detect_row)

        layout.addSpacing(6)
        section2 = QLabel("PROXY CERTIFICATE BUNDLE (OPTIONAL)")
        section2.setObjectName("Section")
        layout.addWidget(section2)

        ca_desc = QLabel(
            "PEM file with the CA certificate(s) of a TLS-inspecting proxy. "
            "It is trusted in addition to the Windows certificate store."
        )
        ca_desc.setObjectName("Desc")
        ca_desc.setWordWrap(True)
        layout.addWidget(ca_desc)

        ca_row = QHBoxLayout()
        self.ca_edit = QLineEdit(str(cfg.get("ca_bundle_path", "") or ""))
        self.ca_edit.setPlaceholderText("C:\\path\\to\\ca-bundle.pem")
        browse_btn = QPushButton("Browse...")
        browse_btn.setObjectName("SecondaryBtn")
        browse_btn.clicked.connect(self._browse_ca)
        ca_row.addWidget(self.ca_edit, 1)
        ca_row.addWidget(browse_btn)
        layout.addLayout(ca_row)

        layout.addStretch()

        btn_row = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryBtn")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._validate_and_accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addStretch()
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

    def _auto_detect(self):
        self.detect_btn.setEnabled(False)
        self.detect_btn.setText("Detecting...")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            host, port = netconfig.detect_proxy_values()
        finally:
            QApplication.restoreOverrideCursor()
            self.detect_btn.setEnabled(True)
            self.detect_btn.setText("Auto-Detect Proxy")
        if host:
            self.host_edit.setText(host)
            self.port_edit.setText(port)
        else:
            QMessageBox.information(self, "Proxy Detection", "No proxy detected from system settings.")

    def _browse_ca(self):
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Select Certificate Bundle",
            self.ca_edit.text().strip(),
            "Certificates (*.pem *.crt *.cer *.ca-bundle);;All files (*.*)",
        )
        if selected:
            self.ca_edit.setText(selected.replace("/", "\\"))

    def _validate_and_accept(self):
        host = self.host_edit.text().strip()
        port = self.port_edit.text().strip()
        # Accept a pasted 'http://host:port' in the host field.
        if host and ("://" in host or ":" in host):
            parsed_host, parsed_port = netconfig.parse_proxy_string(host)
            host = parsed_host
            port = port or parsed_port
        if host and not port:
            QMessageBox.warning(self, "Proxy", "Enter the proxy port.")
            return
        if port and not (port.isdigit() and 0 < int(port) < 65536):
            QMessageBox.warning(self, "Proxy", "The proxy port must be a number between 1 and 65535.")
            return
        if port and not host:
            QMessageBox.warning(self, "Proxy", "Enter the proxy host, or clear the port.")
            return

        ca_path = self.ca_edit.text().strip().strip('"')
        if ca_path:
            error = netconfig.validate_ca_bundle(ca_path)
            if error:
                QMessageBox.warning(self, "Certificate Bundle", error)
                return

        self.host_edit.setText(host)
        self.port_edit.setText(port)
        self.ca_edit.setText(ca_path)
        self.accept()

    def values(self):
        return {
            "proxy_url": self.host_edit.text().strip(),
            "proxy_port": self.port_edit.text().strip(),
            "ca_bundle_path": self.ca_edit.text().strip(),
            "proxy_auto_detect": self.auto_check.isChecked(),
        }


def edit_proxy_settings(cfg, parent=None):
    """Show the dialog for `cfg`; on Save update `cfg` in place, persist it and return True."""
    dialog = ProxySettingsDialog(cfg, parent)
    if dialog.exec() != QDialog.Accepted:
        return False
    cfg.update(dialog.values())
    config.save_config(cfg)
    return True


class UpdateFlow(QObject):
    """
    Check GitHub for the latest release without blocking the UI, then offer to upgrade
    (newer release) or reinstall (same release).

    quit_callback          - called after a successful upgrade was scheduled; must exit the app.
    open_proxy_settings    - callable returning True when settings were saved (enables retry).
    """

    def __init__(self, quit_callback, open_proxy_settings=None, parent_widget=None, parent=None):
        super().__init__(parent)
        self.quit_callback = quit_callback
        self.open_proxy_settings = open_proxy_settings
        self.parent_widget = parent_widget
        self._busy = False
        self._result = None
        self._thread = None
        self._on_done = None
        self._progress = None
        self._poll = QTimer(self)
        self._poll.setInterval(100)
        self._poll.timeout.connect(self._check_worker)

    # ---------------------------------------------------------------- worker plumbing
    def _run(self, label, fn, on_done):
        self._result = None
        self._on_done = on_done

        def work():
            try:
                self._result = (fn(), None)
            except Exception as e:  # pragma: no cover - defensive
                self._result = (None, e)

        self._progress = QProgressDialog(label, "", 0, 0, self.parent_widget)
        self._progress.setWindowTitle("Taskbar Metering")
        self._progress.setCancelButton(None)
        self._progress.setWindowFlags(
            Qt.Dialog | Qt.CustomizeWindowHint | Qt.WindowTitleHint | Qt.WindowStaysOnTopHint
        )
        self._progress.setMinimumDuration(0)
        self._progress.setMinimumWidth(320)
        self._progress.show()

        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()
        self._poll.start()

    def _check_worker(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._poll.stop()
        if self._progress is not None:
            self._progress.close()
            self._progress.deleteLater()
            self._progress = None
        value, error = self._result if self._result else (None, RuntimeError("no result"))
        on_done, self._on_done, self._thread = self._on_done, None, None
        on_done(value, error)

    def _box(self, icon, title, text, informative=""):
        box = QMessageBox(self.parent_widget)
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setText(text)
        if informative:
            box.setInformativeText(informative)
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        return box

    # ---------------------------------------------------------------- flow
    def start(self):
        if self._busy:
            return
        self._busy = True
        self._run("Checking for updates...", updater.check_for_update, self._on_checked)

    def _finish(self):
        self._busy = False

    def _on_checked(self, status, error):
        if error is not None or not status or not status.get("ok"):
            message = (status or {}).get("error") or f"Failed to check for updates: {error}"
            box = self._box(QMessageBox.Warning, "Update Check Failed", "Could not check for updates.", message)
            settings_btn = None
            if self.open_proxy_settings:
                settings_btn = box.addButton("Network / Proxy Settings...", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Close)
            box.exec()
            self._finish()
            if settings_btn is not None and box.clickedButton() is settings_btn:
                if self.open_proxy_settings():
                    self.start()
            return

        current = status["current_version"]
        latest = status["latest_tag"]
        newer = status["newer"]

        if not updater.can_self_update() or not status["download_url"]:
            if newer:
                text = f"Version {latest} is available (you have {current})."
            else:
                text = f"You are running the latest version ({current})."
            if not updater.can_self_update():
                detail = "Automatic upgrade is only available in the packaged application."
            else:
                detail = "The release has no downloadable executable yet."
            detail += f"\n\nReleases: {updater.GITHUB_RELEASES_PAGE}"
            self._box(QMessageBox.Information, "Check for Updates", text, detail).exec()
            self._finish()
            return

        if newer:
            box = self._box(
                QMessageBox.Question,
                "Update Available",
                f"Version {latest} is available (you have {current}).",
                "Would you like to upgrade now? The application will restart.",
            )
            action_btn = box.addButton("Upgrade", QMessageBox.AcceptRole)
            box.addButton("Not Now", QMessageBox.RejectRole)
            box.setDefaultButton(action_btn)
        else:
            box = self._box(
                QMessageBox.Question,
                "No Updates",
                f"You are running the latest version ({current}).",
                f"Would you like to reinstall {latest}? The application will restart.",
            )
            action_btn = box.addButton("Reinstall", QMessageBox.AcceptRole)
            close_btn = box.addButton("Close", QMessageBox.RejectRole)
            box.setDefaultButton(close_btn)
        box.exec()

        if box.clickedButton() is not action_btn:
            self._finish()
            return

        label = f"Downloading {latest}..."
        self._run(label, lambda: updater.perform_upgrade(force=not newer, status=status), self._on_upgraded)

    def _on_upgraded(self, result, error):
        success, message = result if result else (False, f"Upgrade failed: {error}")
        self._finish()
        if success:
            self._box(QMessageBox.Information, "Updating", message).exec()
            self.quit_callback()
        else:
            self._box(QMessageBox.Warning, "Update Failed", message).exec()
