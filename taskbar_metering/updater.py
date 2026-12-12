"""
Auto-update module for Taskbar Metering
Handles checking for new releases on GitHub and upgrading the application
"""

import hashlib
import json
import logging
import os
import re
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

from . import config, netconfig

logger = logging.getLogger(__name__)

GITHUB_API_URL = "https://api.github.com/repos/silviudobrica/taskbar_metering/releases/latest"
GITHUB_RELEASES_PAGE = "https://github.com/silviudobrica/taskbar_metering/releases"
ASSET_NAME = config.EXE_NAME
CHECKSUM_ASSET_NAME = ASSET_NAME + ".sha256"
_REQUEST_HEADERS = {"User-Agent": "TaskbarMetering-Updater", "Accept": "application/vnd.github+json"}


def parse_version(version_str):
    """Parse a version string like 'v1.1.0' into a tuple for comparison."""
    try:
        parts = re.findall(r"\d+", str(version_str).split("-", 1)[0])
        return tuple(int(p) for p in parts) if parts else (0, 0, 0)
    except (ValueError, AttributeError):
        return (0, 0, 0)


def _fetch_latest_release():
    request = urllib.request.Request(GITHUB_API_URL, headers=_REQUEST_HEADERS)
    with netconfig.open_url(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def describe_network_error(exc):
    """Short, user-facing explanation of a failed request."""
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in str(exc):
        return (
            "The server certificate could not be verified. If you are behind a corporate proxy, "
            "add its certificate bundle in Network / Proxy Settings."
        )
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 407:
            return "The proxy requires authentication, which is not supported."
        if exc.code == 404:
            return "No published release was found."
        if exc.code == 403:
            return "GitHub refused the request (rate limit reached). Try again later."
        return f"GitHub returned HTTP {exc.code}."
    return f"Could not reach GitHub ({reason}). Check your connection or Network / Proxy Settings."


def check_for_update():
    """
    Query the latest GitHub release. Never raises. Returns a dict:
      ok, error, latest_tag, current_version, newer, download_url, checksum_url
    """
    result = {
        "ok": False,
        "error": None,
        "latest_tag": None,
        "current_version": config.APP_VERSION,
        "newer": False,
        "download_url": None,
        "checksum_url": None,
    }
    try:
        data = _fetch_latest_release()
    except Exception as e:
        logger.warning(f"Failed to check for updates: {e}")
        result["error"] = describe_network_error(e)
        return result

    result["ok"] = True
    result["latest_tag"] = data.get("tag_name") or "v0.0.0"
    result["newer"] = parse_version(result["latest_tag"]) > parse_version(config.APP_VERSION)
    assets = {a.get("name"): a.get("browser_download_url") for a in data.get("assets", [])}
    result["download_url"] = assets.get(ASSET_NAME)
    result["checksum_url"] = assets.get(CHECKSUM_ASSET_NAME)
    return result


def download_exe(download_url, target_path):
    """Download the release executable from GitHub"""
    try:
        logger.info(f"Downloading from {download_url}")
        request = urllib.request.Request(download_url, headers={"User-Agent": _REQUEST_HEADERS["User-Agent"]})
        with netconfig.open_url(request, timeout=60) as response, open(target_path, "wb") as out:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
        if os.path.getsize(target_path) < 1024 * 1024:
            logger.error("Downloaded file is implausibly small; discarding")
            os.remove(target_path)
            return False
        logger.info(f"Downloaded to {target_path}")
        return True
    except Exception as e:
        logger.error(f"Failed to download: {e}")
        return False


def verify_checksum(file_path, checksum_url):
    """Compare the file's SHA-256 with the release's published checksum. Returns an error or None."""
    try:
        request = urllib.request.Request(checksum_url, headers={"User-Agent": _REQUEST_HEADERS["User-Agent"]})
        with netconfig.open_url(request, timeout=20) as response:
            expected = response.read(4096).decode("ascii", errors="ignore").split()[0].lower()
    except Exception as e:
        logger.error(f"Failed to download checksum: {e}")
        return "Could not download the release checksum to verify the update."

    digest = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        logger.error("Checksum mismatch: expected %s, got %s", expected, digest.hexdigest())
        return "The downloaded update is corrupt (checksum mismatch)."
    return None


def _target_exe():
    """Path of the executable to replace: the registered install if present, else the running exe."""
    if not getattr(sys, "frozen", False):
        return None
    try:
        from . import installer
        info = installer.get_registered_install_info()
        if info.get("installed") and info.get("exe_path"):
            return info["exe_path"]
    except Exception:
        pass
    return sys.executable


def _write_swap_script(new_exe, target_exe):
    """Helper script: waits for the app to exit, swaps the exe (with retries) and relaunches."""
    script = f"""@echo off
timeout /t 2 /nobreak >nul
taskkill /F /IM {ASSET_NAME} /T >nul 2>&1
set /a tries=0
:retry
move /Y "{new_exe}" "{target_exe}" >nul 2>&1
if not errorlevel 1 goto done
set /a tries+=1
if %tries% GEQ 20 goto fail
timeout /t 1 /nobreak >nul
goto retry
:done
start "" "{target_exe}" --run
goto end
:fail
del "{new_exe}" >nul 2>&1
:end
(goto) 2>nul & del "%~f0"
"""
    script_path = os.path.join(os.path.dirname(new_exe), "swap_and_restart.bat")
    with open(script_path, "w", encoding="ascii", errors="replace") as f:
        f.write(script)
    return script_path


def can_self_update():
    """Self-update only works for the packaged executable."""
    return bool(getattr(sys, "frozen", False))


def perform_upgrade(force=False, status=None):
    """
    Download the latest release and schedule the swap.

    force=True reinstalls the latest release even when it is not newer than the running one.
    status may be a fresh check_for_update() result, to avoid a second API call.

    The running executable cannot overwrite itself, so a detached helper script waits for
    the app to exit, replaces the exe and relaunches it. On success the caller MUST quit
    the application promptly. Returns (success, message).
    """
    try:
        target_exe = _target_exe()
        if not target_exe:
            return False, "Cannot upgrade when running from source"

        status = status or check_for_update()
        if not status["ok"]:
            return False, status["error"] or "Failed to fetch release information"
        if not status["newer"] and not force:
            return False, "Already running the latest version"
        if not status["download_url"]:
            return False, "No executable found in latest release"

        temp_dir = tempfile.mkdtemp(prefix="taskbar_meter_update_")
        new_exe = os.path.join(temp_dir, "taskbar_meter_new.exe")
        if not download_exe(status["download_url"], new_exe):
            return False, "Failed to download update"
        if status.get("checksum_url"):
            error = verify_checksum(new_exe, status["checksum_url"])
            if error:
                os.remove(new_exe)
                return False, error

        script = _write_swap_script(new_exe, target_exe)
        subprocess.Popen(
            ["cmd.exe", "/c", script],
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
            close_fds=True,
        )
        verb = "Updating to" if status["newer"] else "Reinstalling"
        return True, f"{verb} {status['latest_tag']}. The application will restart."

    except Exception as e:
        logger.error(f"Upgrade failed: {e}")
        return False, f"Upgrade failed: {str(e)}"
