"""Dashboard flyout: one card per active sensor with gauge, current value, range and sparkline."""

import time

from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import sensors
from . import taskbar
from .widgets import Gauge, Sparkline

_STYLE = """
    QWidget#Container {
        background-color: rgba(18, 18, 20, 0.96);
        border: 1px solid rgba(255, 255, 255, 0.10);
        border-radius: 12px;
    }
    QFrame#Card {
        background-color: rgba(255, 255, 255, 0.03);
        border: 1px solid rgba(255, 255, 255, 0.05);
        border-radius: 8px;
    }
    QLabel { font-family: 'Segoe UI', sans-serif; background: transparent; border: none; }
    QLabel#Title { font-size: 14px; font-weight: bold; color: #FFFFFF; }
    QLabel#MetricLabel { font-size: 12px; font-weight: bold; color: #E2E8F0; }
    QLabel#MetricValue { font-size: 15px; font-weight: bold; color: #FFFFFF; }
    QLabel#MetricRange { font-size: 10px; color: #78909C; }
    QLabel#Empty { font-size: 12px; color: #78909C; }
    QPushButton {
        background-color: transparent; border: none; border-radius: 4px;
        font-size: 12px; font-weight: bold; color: #90A4AE; padding: 4px 8px;
    }
    QPushButton:hover { color: #FFFFFF; background-color: rgba(255, 255, 255, 0.08); }
    QScrollArea { background: transparent; border: none; }
    QScrollBar:vertical { background: transparent; width: 6px; margin: 0; }
    QScrollBar::handle:vertical { background: rgba(255,255,255,0.18); border-radius: 3px; min-height: 20px; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""

_WIDTH = 360
_CARD_HEIGHT = 108
_CARD_SPACING = 8
_CHROME_HEIGHT = 64   # header + margins
_MAX_HEIGHT = 560


class _Card(QFrame):
    def __init__(self, key, meta, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("Card")
        self.setFixedHeight(_CARD_HEIGHT)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.gauge = Gauge(meta["color"], meta["max"], self)
        top.addWidget(self.gauge)

        text = QVBoxLayout()
        text.setSpacing(1)
        name = QLabel(meta["label"])
        name.setObjectName("MetricLabel")
        self.value_label = QLabel("--")
        self.value_label.setObjectName("MetricValue")
        self.range_label = QLabel("")
        self.range_label.setObjectName("MetricRange")
        text.addWidget(name)
        text.addWidget(self.value_label)
        text.addWidget(self.range_label)
        top.addLayout(text, 1)
        outer.addLayout(top, 1)

        self.sparkline = Sparkline(meta["color"], meta["max"], self)
        outer.addWidget(self.sparkline)

    def update_metric(self, value, history):
        self.gauge.set_value(value)
        self.value_label.setText(sensors.format_value(self.key, value, precise=True))
        seen = [v for v in history if v is not None]
        if seen:
            low = sensors.format_value(self.key, min(seen))
            high = sensors.format_value(self.key, max(seen))
            self.range_label.setText(f"min {low}  ·  max {high}")
        else:
            self.range_label.setText("Unavailable" if value is None else "")
        self.sparkline.set_history(history)


class FlyoutPanel(QWidget):
    def __init__(self, open_settings, parent=None):
        super().__init__(parent)
        self._cards = {}
        self._hidden_at = 0.0

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(_STYLE)

        self._container = QWidget(self)
        self._container.setObjectName("Container")
        layout = QVBoxLayout(self._container)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Taskbar Metering")
        title.setObjectName("Title")
        settings_btn = QPushButton("⚙  Settings")
        settings_btn.setCursor(Qt.PointingHandCursor)
        settings_btn.clicked.connect(open_settings)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(settings_btn)
        layout.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        self._list = QVBoxLayout(content)
        self._list.setSpacing(_CARD_SPACING)
        self._list.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        app = QGuiApplication.instance()
        app.screenAdded.connect(self._reanchor_soon)
        app.screenRemoved.connect(self._reanchor_soon)
        app.primaryScreenChanged.connect(self._reanchor_soon)

        self.rebuild([])

    def rebuild(self, active_keys):
        while self._list.count():
            widget = self._list.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)  # disappears now, not when the event loop gets to it
                widget.deleteLater()
        self._cards.clear()

        for key in sensors.known(active_keys):
            card = _Card(key, sensors.SENSORS[key])
            self._list.addWidget(card)
            self._cards[key] = card
        if not self._cards:
            empty = QLabel("No sensors selected. Open Settings to choose some.")
            empty.setObjectName("Empty")
            empty.setAlignment(Qt.AlignCenter)
            empty.setFixedHeight(_CARD_HEIGHT)
            self._list.addWidget(empty)
        self._list.addStretch()

        rows = max(1, len(self._cards))
        height = min(_MAX_HEIGHT, _CHROME_HEIGHT + rows * _CARD_HEIGHT + (rows - 1) * _CARD_SPACING)
        self.setFixedSize(_WIDTH, height)
        self._container.setFixedSize(_WIDTH, height)
        if self.isVisible():
            self.reposition()

    def update_metrics(self, values, history):
        for key, card in self._cards.items():
            card.update_metric(values.get(key), history.get(key, ()))

    def reposition(self):
        self.move(*taskbar.position_near_clock(self.width(), self.height(), margin=10))

    def _reanchor_soon(self, *_):
        if self.isVisible():
            QTimer.singleShot(150, self.reposition)

    def toggle(self):
        if self.isVisible():
            self.hide()
        elif time.monotonic() - self._hidden_at > 0.25:
            # (the guard above: clicking the tray icon while the panel is open first hides
            # it through the focus loss below - that click must not reopen it)
            self.reposition()
            self.show()
            self.activateWindow()

    def hideEvent(self, event):
        self._hidden_at = time.monotonic()
        super().hideEvent(event)

    def changeEvent(self, event):
        if event.type() == QEvent.ActivationChange and not self.isActiveWindow():
            self.hide()
        super().changeEvent(event)
