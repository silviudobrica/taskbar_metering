"""Custom-painted widgets: ring gauge (also used for the tray icons) and sparkline."""

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import theme

_TRACK = QColor(50, 50, 55, 160)
_UNAVAILABLE = QColor(110, 110, 115)


def _fit_font(painter, text, rect, preferred, minimum=7):
    """Largest bold font (<= preferred pt) with which `text` fits into `rect`."""
    size = max(minimum, int(preferred))
    while size > minimum:
        painter.setFont(QFont(theme.FONT_FAMILY, size, QFont.Bold))
        fm = painter.fontMetrics()
        if fm.horizontalAdvance(text) <= rect.width() and fm.height() <= rect.height():
            break
        size -= 1
    return QFont(theme.FONT_FAMILY, size, QFont.Bold)


def paint_gauge(painter, size, value, max_value, color, *, pad, pen_width, text_inset, font_pt):
    """Ring gauge with the rounded value in the centre; a dashed ring and '--' when value is None."""
    ring = QRect(pad, pad, size - 2 * pad, size - 2 * pad)
    text_rect = QRect(text_inset, text_inset, size - 2 * text_inset, size - 2 * text_inset)
    painter.setRenderHint(QPainter.Antialiasing)

    if value is None:
        painter.setPen(QPen(_UNAVAILABLE, pen_width, Qt.DashLine))
        painter.drawEllipse(ring)
        text, text_color = "--", QColor(theme.TEXT_MUTED)
    else:
        painter.setPen(QPen(_TRACK, pen_width))
        painter.drawEllipse(ring)
        ratio = min(max(value / max_value, 0.0), 1.0)
        painter.setPen(QPen(QColor(color), pen_width))
        painter.drawArc(ring, 90 * 16, -int(ratio * 360 * 16))
        text, text_color = str(int(round(value))), QColor("#FFFFFF")

    painter.setFont(_fit_font(painter, text, text_rect, font_pt))
    painter.setPen(text_color)
    painter.drawText(text_rect, Qt.AlignCenter, text)


class Gauge(QWidget):
    SIZE = 56

    def __init__(self, color, max_value, parent=None):
        super().__init__(parent)
        self._color = color
        self._max = max_value
        self._value = None
        self.setFixedSize(self.SIZE, self.SIZE)

    def set_value(self, value):
        if value != self._value:
            self._value = value
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        paint_gauge(painter, self.SIZE, self._value, self._max, self._color,
                    pad=4, pen_width=4.0, text_inset=10, font_pt=13)
        painter.end()


class Sparkline(QWidget):
    """Line graph of the recent readings of one sensor (None values leave gaps)."""

    def __init__(self, color, max_value, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self._max = float(max_value)
        self._history = []
        self.setFixedHeight(28)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def set_history(self, history):
        self._history = list(history)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(255, 255, 255, 8))
        n = len(self._history)
        if n < 2:
            painter.end()
            return

        pad = 3
        w, h = self.width(), self.height()
        step = (w - 2 * pad) / (n - 1)
        path = QPainterPath()
        pen_down = False
        for i, value in enumerate(self._history):
            if value is None:
                pen_down = False
                continue
            x = pad + i * step
            y = (h - pad) - min(1.0, max(0.0, value / self._max)) * (h - 2 * pad)
            if pen_down:
                path.lineTo(x, y)
            else:
                path.moveTo(x, y)
                pen_down = True

        pen = QPen(self._color, 1.5)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)
        painter.end()
