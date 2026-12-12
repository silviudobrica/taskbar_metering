"""Companion bar: a compact always-on-top strip next to the clock with the live values as text."""

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QCursor, QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from .. import sensors
from . import taskbar, theme

_COMPACT_LIMIT = 3


class CompanionBar(QWidget):
    def __init__(self, menu, on_click, parent=None):
        super().__init__(parent)
        self._menu = menu
        self._on_click = on_click
        self._labels = {}
        self._values = {}

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda _pos: self._menu.exec(QCursor.pos()))

        self._container = QWidget(self)
        self._container.setObjectName("Container")
        self._container.setStyleSheet("""
            QWidget#Container {
                background-color: rgba(18, 18, 20, 0.88);
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 8px;
            }
            QLabel { color: #ECEFF1; background: transparent; }
        """)
        self._layout = QHBoxLayout(self._container)
        self._layout.setContentsMargins(12, 6, 12, 6)
        self._layout.setSpacing(12)

        # The taskbar can move, auto-hide or change size; keep following it.
        self._anchor_timer = QTimer(self)
        self._anchor_timer.setInterval(2000)
        self._anchor_timer.timeout.connect(self._reanchor)

    def rebuild(self, active_keys, compact, text_size):
        while self._layout.count():
            widget = self._layout.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)  # disappears now, not when the event loop gets to it
                widget.deleteLater()
        self._labels.clear()

        keys = sensors.known(active_keys)
        font = QFont(theme.FONT_FAMILY, text_size, QFont.Bold)
        for key in keys[:_COMPACT_LIMIT] if compact else keys:
            label = QLabel()
            label.setFont(font)
            self._layout.addWidget(label)
            label.show()  # otherwise only shown on the next event-loop pass, after _fit() measured
            self._labels[key] = label
        self.update_metrics(self._values)

    def update_metrics(self, values):
        self._values = values
        for key, label in self._labels.items():
            label.setText(f"{sensors.SENSORS[key]['short']} {sensors.format_value(key, values.get(key))}")
        self._fit()

    def _fit(self):
        self._layout.activate()
        size = self._container.sizeHint()
        if size != self.size():
            self._container.setFixedSize(size)
            self.setFixedSize(size)
        self._reanchor()

    def _reanchor(self):
        if self.isVisible():
            x, y = taskbar.position_near_clock(self.width(), self.height(), margin=8)
            if (x, y) != (self.x(), self.y()):
                self.move(x, y)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._on_click()
        super().mousePressEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._anchor_timer.start()
        self._reanchor()

    def hideEvent(self, event):
        self._anchor_timer.stop()
        super().hideEvent(event)
