"""Locates the Windows taskbar so the flyout / companion bar can sit next to the clock."""

import ctypes
import os
from ctypes import wintypes

from PySide6.QtGui import QCursor, QGuiApplication


def _window_rect(hwnd):
    if not hwnd:
        return None
    get_window_rect = ctypes.windll.user32.GetWindowRect
    get_window_rect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    rect = wintypes.RECT()
    return rect if get_window_rect(hwnd, ctypes.byref(rect)) else None


def _taskbar_rects():
    """Rectangles of the primary and all secondary-monitor taskbars."""
    if os.name != "nt":
        return []
    rects = []
    try:
        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = wintypes.HWND
        user32.FindWindowExW.restype = wintypes.HWND
        user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]

        rect = _window_rect(user32.FindWindowW("Shell_TrayWnd", None))
        if rect:
            rects.append(rect)
        hwnd = None
        while True:
            hwnd = user32.FindWindowExW(None, hwnd, "Shell_SecondaryTrayWnd", None)
            if not hwnd:
                break
            rect = _window_rect(hwnd)
            if rect:
                rects.append(rect)
    except Exception:
        pass
    return rects


def _overlap(rect, geom):
    width = min(rect.right, geom.right()) - max(rect.left, geom.left())
    height = min(rect.bottom, geom.bottom()) - max(rect.top, geom.top())
    return width * height if width > 0 and height > 0 else 0


def _taskbar_on(screen):
    rects = _taskbar_rects()
    if not rects:
        return None
    geom = screen.geometry()
    best = max(rects, key=lambda r: _overlap(r, geom))
    return best if _overlap(best, geom) else rects[0]


def position_near_clock(width, height, margin=10):
    """Top-left (x, y) for a width x height window next to the taskbar clock on the cursor's screen."""
    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    if screen is None:
        return 0, 0

    geom = screen.geometry()
    avail = screen.availableGeometry()
    x = avail.right() - width - margin
    y = avail.bottom() - height - margin

    taskbar = _taskbar_on(screen)
    if taskbar is not None:
        horizontal = (taskbar.right - taskbar.left) >= (taskbar.bottom - taskbar.top)
        if horizontal:
            x = taskbar.right - width - margin
            if taskbar.top <= geom.top() + 4:      # taskbar at the top
                y = taskbar.bottom + margin
            else:                                  # taskbar at the bottom
                y = taskbar.top - height - margin
        elif taskbar.left <= geom.left() + 4:      # taskbar on the left
            x = taskbar.right + margin
        else:                                      # taskbar on the right
            x = taskbar.left - width - margin

    x = max(geom.left() + margin, min(x, geom.right() - width - margin))
    y = max(geom.top() + margin, min(y, geom.bottom() - height - margin))
    return x, y
