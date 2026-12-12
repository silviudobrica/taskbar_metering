"""Settings and About dialogs."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QPushButton, QSpinBox,
                               QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .. import config, sensors
from . import theme

_WINDOW_FLAGS = Qt.Window | Qt.CustomizeWindowHint | Qt.WindowTitleHint | Qt.WindowCloseButtonHint
_KEY_ROLE = Qt.UserRole
_LIMIT_ROLE = Qt.UserRole + 1


def _section(text):
    label = QLabel(text.upper())
    label.setObjectName("Section")
    return label


def _dot_icon(color):
    pixmap = QPixmap(12, 12)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(2, 2, 8, 8)
    painter.end()
    return QIcon(pixmap)


class _LimitDelegate(QStyledItemDelegate):
    """Edits the alert limit of a sensor row with a spin box (0 = Off)."""

    def createEditor(self, parent, option, index):
        meta = sensors.SENSORS[index.siblingAtColumn(0).data(_KEY_ROLE)]
        editor = QSpinBox(parent)
        editor.setRange(0, int(meta["max"]) * 2)
        editor.setSuffix(f" {meta['unit']}")
        editor.setSpecialValueText("Off")
        return editor

    def setEditorData(self, editor, index):
        editor.setValue(int(index.data(_LIMIT_ROLE) or 0))

    def setModelData(self, editor, model, index):
        editor.interpretText()
        model.setData(index, editor.value(), _LIMIT_ROLE)
        model.setData(index, editor.text(), Qt.DisplayRole)


class SettingsDialog(QDialog):
    """
    Everything configurable in one place: which sensors are shown (and in which order),
    their alert limits, and the general display / behaviour options.
    Call values() after exec() returned Accepted.
    """

    def __init__(self, cfg, can_launch_on_startup=True, open_proxy_settings=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{config.APP_NAME} Settings")
        self.setWindowFlags(_WINDOW_FLAGS)
        self.setStyleSheet(theme.DIALOG_STYLE)
        self.setFixedSize(520, 600)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)

        # ---------------------------------------------------------------- sensors
        layout.addWidget(_section("Sensors"))
        hint = QLabel(
            "Tick the sensors to show. Their order here is their order in the tray, from left "
            "to right. Double-click an alert limit to get a notification when it is exceeded."
        )
        hint.setObjectName("Desc")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Sensor", "Alert above"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.setColumnWidth(1, 110)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setItemDelegateForColumn(1, _LimitDelegate(self.table))
        self.table.itemSelectionChanged.connect(self._update_move_buttons)

        self.up_btn = QPushButton("▲")
        self.down_btn = QPushButton("▼")
        for button, tip, step in ((self.up_btn, "Move up", -1), (self.down_btn, "Move down", 1)):
            button.setFixedWidth(36)
            button.setToolTip(tip)
            button.clicked.connect(lambda _checked=False, s=step: self._move_selected(s))
        move_col = QVBoxLayout()
        move_col.addWidget(self.up_btn)
        move_col.addWidget(self.down_btn)
        move_col.addStretch()

        table_row = QHBoxLayout()
        table_row.addWidget(self.table, 1)
        table_row.addLayout(move_col)
        layout.addLayout(table_row, 1)

        self._hwinfo_note = QLabel(
            "Temperature sensors need HWiNFO running with Shared Memory Support enabled; "
            "disk and RAM sensors appear here once they have been detected."
        )
        self._hwinfo_note.setObjectName("Desc")
        self._hwinfo_note.setWordWrap(True)
        layout.addWidget(self._hwinfo_note)

        # Sensors that are enabled but not detected right now (e.g. HWiNFO is closed)
        # are carried over untouched so they come back when the hardware does.
        active = cfg.get("active_sensors", [])
        self._undetected_active = [k for k in active if k not in sensors.SENSORS]
        thresholds = cfg.get("thresholds", {})
        self._undetected_thresholds = {k: v for k, v in thresholds.items() if k not in sensors.SENSORS}
        ordered = sensors.known(active) + [k for k in sensors.SENSORS if k not in active]
        for key in ordered:
            self._add_row(key, key in active, thresholds.get(key, 0))
        if self.table.rowCount():
            self.table.selectRow(0)

        # ---------------------------------------------------------------- general
        layout.addSpacing(6)
        layout.addWidget(_section("General"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        self.poll_combo = QComboBox()
        rates = sorted(set(config.POLL_RATES) | {cfg["poll_rate"]})
        for seconds in rates:
            self.poll_combo.addItem(f"{seconds} second{'s' if seconds != 1 else ''}", seconds)
        self.poll_combo.setCurrentIndex(rates.index(cfg["poll_rate"]))
        grid.addWidget(QLabel("Refresh every"), 0, 0)
        grid.addWidget(self.poll_combo, 0, 1)

        self.tray_size_spin = self._size_spin(cfg["tray_icon_font_size"], config.TRAY_FONT_RANGE)
        grid.addWidget(QLabel("Tray number size"), 0, 2)
        grid.addWidget(self.tray_size_spin, 0, 3)

        self.companion_check = QCheckBox("Show companion bar")
        self.companion_check.setToolTip("A compact text strip with the live values next to the clock")
        self.companion_check.setChecked(bool(cfg.get("show_companion_bar", True)))
        grid.addWidget(self.companion_check, 1, 0, 1, 2)

        self.companion_size_spin = self._size_spin(cfg["companion_font_size"], config.COMPANION_FONT_RANGE)
        self._companion_size_label = QLabel("Companion text size")
        grid.addWidget(self._companion_size_label, 1, 2)
        grid.addWidget(self.companion_size_spin, 1, 3)

        self.compact_check = QCheckBox("Companion bar: first 3 sensors only")
        self.compact_check.setChecked(bool(cfg.get("companion_compact_mode", False)))
        grid.addWidget(self.compact_check, 2, 0, 1, 4)

        self.startup_check = QCheckBox("Launch on Windows startup")
        self.startup_check.setChecked(bool(cfg.get("launch_on_startup", True)) and can_launch_on_startup)
        self.startup_check.setEnabled(can_launch_on_startup)
        if not can_launch_on_startup:
            self.startup_check.setToolTip("Only available in the packaged application")
        grid.addWidget(self.startup_check, 3, 0, 1, 2)

        self.hotkey_check = QCheckBox("Global hotkey Ctrl+Shift+M")
        self.hotkey_check.setToolTip("Show / hide the dashboard from anywhere")
        self.hotkey_check.setChecked(bool(cfg.get("hotkey_enabled", True)))
        grid.addWidget(self.hotkey_check, 3, 2, 1, 2)
        layout.addLayout(grid)

        self.companion_check.toggled.connect(self._update_companion_options)
        self._update_companion_options()

        # ---------------------------------------------------------------- buttons
        layout.addSpacing(10)
        buttons = QHBoxLayout()
        if open_proxy_settings is not None:
            proxy_btn = QPushButton("Network / Proxy...")
            proxy_btn.clicked.connect(lambda: open_proxy_settings(self))
            buttons.addWidget(proxy_btn)
        buttons.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self.accept)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(save_btn)
        layout.addLayout(buttons)

    # -------------------------------------------------------------------- helpers
    @staticmethod
    def _size_spin(value, value_range):
        spin = QSpinBox()
        spin.setRange(*value_range)
        spin.setSuffix(" pt")
        spin.setValue(int(value))
        return spin

    def _add_row(self, key, checked, limit):
        meta = sensors.SENSORS[key]
        row = self.table.rowCount()
        self.table.insertRow(row)

        name = QTableWidgetItem(meta["label"])
        name.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
        name.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        name.setData(_KEY_ROLE, key)
        name.setIcon(_dot_icon(meta["color"]))
        self.table.setItem(row, 0, name)

        limit = int(limit or 0)
        alert = QTableWidgetItem(f"{limit} {meta['unit']}" if limit else "Off")
        alert.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
        alert.setData(_LIMIT_ROLE, limit)
        self.table.setItem(row, 1, alert)

    def _move_selected(self, step):
        row = self.table.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.table.rowCount():
            return
        for column in range(self.table.columnCount()):
            moving = self.table.takeItem(row, column)
            other = self.table.takeItem(target, column)
            self.table.setItem(target, column, moving)
            self.table.setItem(row, column, other)
        self.table.selectRow(target)

    def _update_move_buttons(self):
        row = self.table.currentRow()
        self.up_btn.setEnabled(row > 0)
        self.down_btn.setEnabled(0 <= row < self.table.rowCount() - 1)

    def _update_companion_options(self):
        enabled = self.companion_check.isChecked()
        self.compact_check.setEnabled(enabled)
        self.companion_size_spin.setEnabled(enabled)
        self._companion_size_label.setEnabled(enabled)

    # -------------------------------------------------------------------- result
    def values(self):
        active = []
        thresholds = dict(self._undetected_thresholds)
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            key = item.data(_KEY_ROLE)
            if item.checkState() == Qt.Checked:
                active.append(key)
            limit = int(self.table.item(row, 1).data(_LIMIT_ROLE) or 0)
            if limit > 0:
                thresholds[key] = limit
        return {
            "active_sensors": active + self._undetected_active,
            "thresholds": thresholds,
            "poll_rate": self.poll_combo.currentData(),
            "tray_icon_font_size": self.tray_size_spin.value(),
            "companion_font_size": self.companion_size_spin.value(),
            "show_companion_bar": self.companion_check.isChecked(),
            "companion_compact_mode": self.compact_check.isChecked(),
            "launch_on_startup": self.startup_check.isChecked() if self.startup_check.isEnabled() else None,
            "hotkey_enabled": self.hotkey_check.isChecked(),
        }


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"About {config.APP_NAME}")
        self.setWindowFlags(_WINDOW_FLAGS)
        self.setStyleSheet(theme.DIALOG_STYLE)
        self.setFixedSize(420, 250)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 18)
        layout.setSpacing(6)

        title = QLabel(config.APP_NAME)
        title.setObjectName("Title")
        layout.addWidget(title)

        for text in (
            f"Version {config.APP_VERSION}",
            "Real-time hardware metrics next to the taskbar clock.",
            "Licensed under the Apache License 2.0.",
        ):
            label = QLabel(text)
            label.setObjectName("Desc")
            layout.addWidget(label)

        link = QLabel(f'<a href="{config.GITHUB_URL}" style="color:{theme.ACCENT};">GitHub repository</a>')
        link.setOpenExternalLinks(True)
        layout.addWidget(link)
        layout.addStretch()

        buttons = QHBoxLayout()
        buttons.addStretch()
        close_btn = QPushButton("Close")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)
