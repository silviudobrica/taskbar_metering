"""Command-line entry: logging setup and dispatch to the tray app, installer or uninstaller."""

import argparse
import logging
import logging.handlers
import os
import sys

from . import config


def setup_logging():
    handler = logging.handlers.RotatingFileHandler(
        os.path.join(config.get_log_dir(), "app.log"),
        maxBytes=1024 * 1024, backupCount=2, encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)

    def handle_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        logging.critical("Unhandled exception", exc_info=(exc_type, exc_value, exc_traceback))

    sys.excepthook = handle_exception


def run_installer_gui():
    from PySide6.QtWidgets import QApplication

    from .ui.installer_window import InstallerWindow

    app = QApplication(sys.argv)
    window = InstallerWindow()
    window.show()
    return app.exec()


def main():
    parser = argparse.ArgumentParser(prog="taskbar_meter", description=config.APP_NAME)
    parser.add_argument("--version", action="version", version=f"{config.APP_NAME} {config.APP_VERSION}")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="start the tray app")
    mode.add_argument("--install", action="store_true", help="open the install / manage window")
    mode.add_argument("--uninstall", action="store_true", help="uninstall the application (settings are kept)")
    args = parser.parse_args()

    setup_logging()
    from . import installer

    if args.uninstall:
        installer.uninstall()
        sys.exit(0)

    # The packaged exe opens the install / manage window by default (the Start Menu and
    # startup entries pass --run); from source there is nothing to install, so just run.
    if args.run or (not args.install and not installer.is_frozen()):
        from .ui import tray

        sys.exit(tray.run_app())
    sys.exit(run_installer_gui())
