"""Install wizard / manage window shown when the packaged exe is started without --run."""

import logging
import os
import subprocess

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from .. import config, installer
from . import network, theme

logger = logging.getLogger(__name__)


class InstallerWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = config.load_config()
        self.install_info = installer.get_registered_install_info()
        self._update_flow = None
        self.proxy_status = None

        self.setObjectName("Window")
        self.setWindowTitle(f"{config.APP_NAME} Setup")
        self.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setStyleSheet(theme.DIALOG_STYLE)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(30, 24, 30, 24)
        self._layout.setSpacing(12)

        title = QLabel(config.APP_NAME)
        title.setObjectName("Title")
        self._layout.addWidget(title)

        if self.install_info["installed"]:
            self._init_manage_ui()
        else:
            self._init_install_ui()

    def _button(self, text, slot, name=None):
        button = QPushButton(text)
        if name:
            button.setObjectName(name)
        button.clicked.connect(slot)
        return button

    def _desc(self, text):
        label = QLabel(text)
        label.setObjectName("Desc")
        label.setWordWrap(True)
        self._layout.addWidget(label)
        return label

    def _section(self, text):
        label = QLabel(text.upper())
        label.setObjectName("Section")
        self._layout.addWidget(label)

    # ------------------------------------------------------------------ fresh install
    def _init_install_ui(self):
        self.setFixedSize(520, 380)
        can_install = installer.is_frozen()

        self._desc("Hardware metrics right next to your taskbar clock.")
        self._layout.addSpacing(6)

        self._section("Installation folder")
        path_row = QHBoxLayout()
        self.path_edit = QLineEdit(self.install_info["install_dir"])
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(self._button("Browse...", self._browse_folder))
        self._layout.addLayout(path_row)

        self.startup_check = QCheckBox("Launch automatically on Windows startup")
        self.startup_check.setChecked(bool(self.cfg.get("launch_on_startup", True)))
        self._layout.addWidget(self.startup_check)

        proxy_row = QHBoxLayout()
        proxy_row.addWidget(self._button("Network / Proxy...", self.open_proxy_settings))
        self.proxy_status = QLabel()
        self.proxy_status.setObjectName("Desc")
        proxy_row.addWidget(self.proxy_status, 1)
        self._layout.addLayout(proxy_row)
        self._refresh_proxy_status()

        self._desc(
            "Temperature sensors are read from HWiNFO: keep it running with "
            "Shared Memory Support enabled."
            if can_install else
            "Running from source: installing is only available in the packaged application."
        )
        self._layout.addStretch()

        buttons = QHBoxLayout()
        buttons.addWidget(self._button("Run Without Installing", self._run_standalone))
        buttons.addStretch()
        install_btn = self._button("Install && Launch", self._install, "PrimaryBtn")
        install_btn.setEnabled(can_install)
        install_btn.setDefault(True)
        buttons.addWidget(install_btn)
        self._layout.addLayout(buttons)

    def _browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Installation Folder", self.path_edit.text())
        if folder:
            self.path_edit.setText(os.path.normpath(folder))

    def _run_standalone(self):
        self._launch(None)

    def _install(self):
        launch_on_startup = self.startup_check.isChecked()
        self._install_to(self.path_edit.text().strip(), launch_on_startup, "Installation Complete",
                         f"{config.APP_NAME} has been installed.")

    # ------------------------------------------------------------------ existing install
    def _init_manage_ui(self):
        self.setFixedSize(520, 300)
        info = self.install_info
        installed_version = info.get("display_version") or "unknown"
        same_exe = installer.is_frozen() and installer.same_path(
            installer.current_executable(), info["exe_path"])
        self._can_update = (installer.is_frozen() and not same_exe
                            and installed_version != config.APP_VERSION)

        self._desc(f"Version {installed_version} is installed in:\n{info['install_dir']}")
        if self._can_update:
            self._desc(f"This file is version {config.APP_VERSION}.")
        self._layout.addStretch()

        row1 = QHBoxLayout()
        launch_btn = self._button("Launch", lambda: self._launch(info["exe_path"]), "PrimaryBtn")
        launch_btn.setDefault(True)
        row1.addWidget(launch_btn)
        row1.addWidget(self._button("Check for Updates", self._check_for_updates))
        row1.addWidget(self._button("Network / Proxy...", self.open_proxy_settings))
        self._layout.addLayout(row1)

        row2 = QHBoxLayout()
        repair_btn = self._button(
            f"Install Version {config.APP_VERSION}" if self._can_update else "Repair", self._repair)
        repair_btn.setEnabled(installer.is_frozen())
        repair_btn.setToolTip("Copies this executable over the installed one and re-creates the "
                              "startup entry, shortcut and uninstall registration")
        row2.addWidget(repair_btn)
        row2.addStretch()
        row2.addWidget(self._button("Uninstall", self._uninstall, "DangerBtn"))
        self._layout.addLayout(row2)

    def _repair(self):
        done = "updated" if self._can_update else "repaired"
        self._install_to(self.install_info["install_dir"], bool(self.cfg.get("launch_on_startup", True)),
                         "Done", f"The installation has been {done}. Your settings were kept.")

    def _uninstall(self):
        if installer.uninstall():
            self.close()
            QApplication.quit()

    def _check_for_updates(self):
        if self._update_flow is None:
            self._update_flow = network.UpdateFlow(
                quit_callback=self._quit,
                open_proxy_settings=self.open_proxy_settings,
                parent_widget=self,
                parent=self,
            )
        self._update_flow.start()

    # ------------------------------------------------------------------ shared
    def _install_to(self, target_dir, launch_on_startup, title, message):
        if not target_dir:
            QMessageBox.warning(self, "Installation Folder", "Choose an installation folder.")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            exe_path = installer.install(target_dir, launch_on_startup)
        except Exception as e:
            logger.exception("Installation failed")
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Error", f"Installation failed:\n{e}")
            return
        QApplication.restoreOverrideCursor()

        self.cfg["launch_on_startup"] = launch_on_startup
        config.save_config(self.cfg)
        QMessageBox.information(self, title, message)
        self._launch(exe_path)

    def _launch(self, exe_path):
        """Start the tray app (installed exe, or this exe / script when exe_path is None) and close."""
        try:
            subprocess.Popen(installer.launch_command(exe_path))
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to launch the application:\n{e}")
            return
        self._quit()

    def _quit(self):
        self.close()
        QApplication.quit()

    def open_proxy_settings(self):
        """Returns True when the settings were saved."""
        # Reload first so settings changed by a running tray instance are not overwritten.
        latest = config.load_config()
        for key in network.PROXY_KEYS:
            self.cfg[key] = latest.get(key, self.cfg.get(key))
        saved = network.edit_proxy_settings(self.cfg, self)
        self._refresh_proxy_status()
        return saved

    def _refresh_proxy_status(self):
        if self.proxy_status is None:
            return
        host = str(self.cfg.get("proxy_url", "") or "")
        port = str(self.cfg.get("proxy_port", "") or "")
        text = f"Proxy: {host}:{port}" if host else "Proxy: system default"
        if self.cfg.get("ca_bundle_path"):
            text += "  ·  custom CA bundle"
        self.proxy_status.setText(text)
