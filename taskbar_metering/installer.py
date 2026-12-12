"""
Install / uninstall logic for the packaged executable (per-user, no elevation needed):
copy the exe, startup entry, Start Menu shortcut and Add/Remove Programs registration.
The wizard UI lives in ui/installer_window.py.
"""

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import tempfile

import psutil

try:
    import winreg
except ImportError:  # not on Windows (tests / tooling)
    winreg = None

from . import config, ipc

logger = logging.getLogger(__name__)

RUN_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
UNINSTALL_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\TaskbarMetering"
RUN_VALUE_NAME = "TaskbarMetering"
SHORTCUT_NAME = "Taskbar Metering.lnk"
# Versions <= 1.3.x could install in "administrator mode", which started the app through
# an elevated logon task. Nothing needs elevation any more; the task is only cleaned up.
LEGACY_ADMIN_TASK = "TaskbarMetering_AutoRun"

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def is_frozen():
    """True when running as the packaged executable (PyInstaller)."""
    return bool(getattr(sys, "frozen", False))


def current_executable():
    return sys.executable if is_frozen() else os.path.abspath(sys.argv[0])


def launch_command(exe_path=None):
    """Argument list that starts the tray app (packaged exe, or `python main.py` from source)."""
    if exe_path:
        return [exe_path, "--run"]
    if is_frozen():
        return [sys.executable, "--run"]
    return [sys.executable, os.path.abspath(sys.argv[0]), "--run"]


def _run_hidden(args, timeout=10):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=_NO_WINDOW)


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _quote(path):
    return f'"{path}"'


# --------------------------------------------------------------------------- registry state

def _parse_exe_from_command(command):
    command = (command or "").strip()
    if command.startswith('"'):
        end = command.find('"', 1)
        if end > 1:
            return command[1:end]
    if command.lower().startswith("powershell"):
        return None  # legacy elevated uninstall string; fall back to InstallLocation
    return command.split()[0] if command else None


def get_registered_install_info():
    info = {
        "installed": False,
        "install_dir": config.get_config_dir(),
        "exe_path": None,
        "display_version": None,
    }
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY) as key:
            def value(name):
                try:
                    return winreg.QueryValueEx(key, name)[0]
                except OSError:
                    return None

            info["install_dir"] = value("InstallLocation") or info["install_dir"]
            info["exe_path"] = _parse_exe_from_command(value("UninstallString"))
            info["display_version"] = value("DisplayVersion")
    except (OSError, AttributeError):
        pass

    if not info["exe_path"]:
        info["exe_path"] = os.path.join(info["install_dir"], config.EXE_NAME)
    info["installed"] = os.path.exists(info["exe_path"])
    return info


def register_startup(exe_path, enabled):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, f"{_quote(exe_path)} --run")
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        logger.exception("Failed to update the startup entry")
        return False


def register_uninstaller(exe_path, install_dir):
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY) as key:
            for name, value in (
                ("DisplayName", config.APP_NAME),
                ("UninstallString", f"{_quote(exe_path)} --uninstall"),
                ("DisplayIcon", exe_path),
                ("Publisher", "Silviu Dobrica"),
                ("DisplayVersion", config.APP_VERSION),
                ("InstallLocation", install_dir),
            ):
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
            winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
    except Exception:
        logger.exception("Failed to register the uninstaller")


def _shortcut_path():
    return os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs", SHORTCUT_NAME)


def create_start_menu_shortcut(exe_path):
    def ps_quote(text):
        return "'" + text.replace("'", "''") + "'"

    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut({lnk}); "
        "$s.TargetPath = {exe}; $s.Arguments = '--run'; $s.IconLocation = {exe}; $s.Save()"
    ).format(lnk=ps_quote(_shortcut_path()), exe=ps_quote(exe_path))
    try:
        _run_hidden(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=15)
    except Exception:
        logger.exception("Failed to create the Start Menu shortcut")


# --------------------------------------------------------------------------- legacy admin mode

def _legacy_task_exists():
    try:
        return _run_hidden(["schtasks", "/Query", "/TN", LEGACY_ADMIN_TASK]).returncode == 0
    except Exception:
        return False


def _remove_legacy_task():
    """True when the elevated logon task is gone (deleting it needs elevation)."""
    if not _legacy_task_exists():
        return True
    try:
        _run_hidden(["schtasks", "/Delete", "/TN", LEGACY_ADMIN_TASK, "/F"])
    except Exception:
        pass
    return not _legacy_task_exists()


def migrate_legacy_admin_install(cfg):
    """
    Convert a <= 1.3.x "administrator mode" install to a normal per-user one.
    Only succeeds when this process is elevated (as it is when started by the old logon
    task); otherwise the old setup keeps working and this is retried on the next start.
    """
    if not cfg.get("run_as_admin"):
        return
    if not _remove_legacy_task():
        return
    cfg.pop("run_as_admin", None)
    cfg.pop("installed", None)
    config.save_config(cfg)
    info = get_registered_install_info()
    if info["installed"]:
        register_startup(info["exe_path"], bool(cfg.get("launch_on_startup", True)))
        register_uninstaller(info["exe_path"], info["install_dir"])
        create_start_menu_shortcut(info["exe_path"])
    logger.info("Migrated administrator-mode install to a per-user install")


# --------------------------------------------------------------------------- install

def install(target_dir, launch_on_startup):
    """
    Copy the running executable to `target_dir` and register it. Also used to repair or
    update an existing install. Returns the installed exe path; raises on failure.
    """
    if not is_frozen():
        raise RuntimeError("Installing is only available in the packaged application.")

    source = current_executable()
    target_dir = os.path.normpath(target_dir)
    target = os.path.join(target_dir, config.EXE_NAME)
    os.makedirs(target_dir, exist_ok=True)

    if not same_path(source, target):
        ipc.request_exit()  # a running copy keeps the target file locked
        _kill_other_instances()
        shutil.copy2(source, target)

    register_startup(target, launch_on_startup)
    register_uninstaller(target, target_dir)
    create_start_menu_shortcut(target)
    return target


# --------------------------------------------------------------------------- uninstall

def _message_box(text, title, flags):
    return ctypes.windll.user32.MessageBoxW(0, text, title, flags)


def _kill_other_instances():
    """Kill other taskbar_meter.exe processes, sparing this one and its bootloader parent."""
    keep = {os.getpid(), os.getppid()}
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if proc.info["pid"] not in keep and (proc.info["name"] or "").lower() == config.EXE_NAME:
                proc.kill()
        except psutil.Error:
            pass


def _schedule_file_removal(exe_path, install_dir):
    """The exe cannot delete itself: a detached script removes it after this process exits."""
    script = (
        "@echo off\n"
        "timeout /t 2 /nobreak >nul\n"
        f"taskkill /F /IM {config.EXE_NAME} >nul 2>&1\n"
        f'del /f /q "{exe_path}" >nul 2>&1\n'
        f'rmdir "{install_dir}" >nul 2>&1\n'  # only succeeds if empty (settings are kept)
        '(goto) 2>nul & del "%~f0"\n'
    )
    script_path = os.path.join(tempfile.gettempdir(), "taskbar_meter_uninstall.bat")
    with open(script_path, "w") as f:
        f.write(script)
    subprocess.Popen(["cmd.exe", "/c", script_path], creationflags=_NO_WINDOW, close_fds=True)


def uninstall(stop_running_instance=True):
    """
    Confirm, then remove the startup entry, shortcut, Add/Remove Programs entry and the
    installed executable. Settings and logs are kept. Returns True when the app was
    uninstalled - the caller must then exit promptly so the executable can be deleted.

    stop_running_instance=False is for the tray app uninstalling itself.
    """
    MB_OKCANCEL, MB_ICONQUESTION, MB_ICONINFORMATION, IDOK = 0x1, 0x20, 0x40, 1

    confirmed = _message_box(
        f"Are you sure you want to uninstall {config.APP_NAME}?\n"
        "This removes the startup entry, shortcut and application files.\n"
        "Your settings and logs are kept.",
        "Uninstall Confirmation",
        MB_ICONQUESTION | MB_OKCANCEL,
    )
    if confirmed != IDOK:
        return False

    info = get_registered_install_info()

    if not _remove_legacy_task():
        # Left over from an administrator-mode install; only an elevated process can delete it.
        try:
            if ctypes.windll.shell32.ShellExecuteW(
                    None, "runas", current_executable(), "--uninstall", None, 1) > 32:
                return False  # the elevated copy takes over (and asks again)
        except Exception:
            pass

    if stop_running_instance:
        ipc.request_exit()
    _kill_other_instances()

    register_startup(info["exe_path"], False)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY)
    except OSError:
        pass
    try:
        os.remove(_shortcut_path())
    except OSError:
        pass

    cfg = config.load_config()
    if "run_as_admin" in cfg or "installed" in cfg:
        cfg.pop("run_as_admin", None)
        cfg.pop("installed", None)
        config.save_config(cfg)

    _message_box(
        f"{config.APP_NAME} has been uninstalled.\n\n"
        f"Your settings and logs were kept in:\n{config.get_config_dir()}",
        "Uninstallation Complete",
        MB_ICONINFORMATION,
    )

    # Last step, after the message box: the removal script force-closes whatever is left.
    if info["installed"] and os.path.basename(info["exe_path"]).lower() == config.EXE_NAME:
        try:
            _schedule_file_removal(info["exe_path"], info["install_dir"])
        except Exception:
            logger.exception("Failed to schedule file removal")
            _message_box(
                f"The application file could not be removed automatically:\n{info['exe_path']}",
                "Uninstallation Complete",
                MB_ICONINFORMATION,
            )
    return True
