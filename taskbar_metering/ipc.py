"""Single-instance IPC: a second process talks to the running tray app over a local socket."""

import time

from PySide6.QtNetwork import QLocalSocket

from . import config


def send_command(command, timeout_ms=1200):
    """Send a command (SHOW / EXIT) to the running instance. False if none is running."""
    socket = QLocalSocket()
    socket.connectToServer(config.APP_IPC_SERVER_NAME)
    if not socket.waitForConnected(timeout_ms):
        return False
    socket.write(f"{command.strip()}\n".encode("utf-8"))
    socket.flush()
    socket.waitForBytesWritten(timeout_ms)
    socket.waitForReadyRead(timeout_ms)
    socket.disconnectFromServer()
    return True


def is_instance_running(timeout_ms=250):
    probe = QLocalSocket()
    probe.connectToServer(config.APP_IPC_SERVER_NAME)
    if not probe.waitForConnected(timeout_ms):
        return False
    probe.disconnectFromServer()
    return True


def request_exit(wait_seconds=8):
    """Ask the running instance to quit and wait for it. True once no instance is left."""
    if not send_command("EXIT", timeout_ms=600):
        return True
    deadline = time.monotonic() + max(1, wait_seconds)
    while time.monotonic() < deadline:
        if not is_instance_running():
            return True
        time.sleep(0.2)
    return False
