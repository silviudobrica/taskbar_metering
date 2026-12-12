"""
Network configuration for outbound requests (update checks / downloads):
proxy detection, explicit proxy settings and an optional extra CA bundle.
"""

import logging
import os
import re
import ssl
import urllib.request

from . import config

logger = logging.getLogger(__name__)

_PAC_PROXY_RE = re.compile(r"PROXY\s+([a-zA-Z0-9.-]+:\d+)")
_INTERNET_SETTINGS = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"


def parse_proxy_string(proxy_str):
    """'host:8080' -> ('host', '8080'); 'http://host' -> ('host', '80'); empty -> ('', '')."""
    if not proxy_str:
        return "", ""
    clean = re.sub(r"^[a-zA-Z]+://", "", str(proxy_str).strip()).split("/")[0]
    clean = clean.rsplit("@", 1)[-1]  # drop any user:password@ prefix
    if not clean:
        return "", ""
    host, sep, port = clean.partition(":")
    return host, (port if sep and port else "80")


def build_proxy_dict(host, port):
    host = str(host or "").strip()
    port = str(port or "").strip()
    if host and port:
        proxy = f"http://{host}:{port}"
        return {"http": proxy, "https": proxy}
    return None


def extract_pac_proxy(pac_text):
    """First 'PROXY host:port' directive in a PAC file, or None."""
    match = _PAC_PROXY_RE.search(pac_text or "")
    return match.group(1) if match else None


def _pac_url_from_registry():
    try:
        import winreg
    except ImportError:
        return None
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, _INTERNET_SETTINGS) as key:
                pac_url, _ = winreg.QueryValueEx(key, "AutoConfigURL")
                if pac_url:
                    return pac_url
        except OSError:
            continue
    return None


def _proxy_from_pac(pac_url):
    try:
        # The PAC file itself is fetched directly, never through a proxy.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(pac_url, timeout=5) as response:
            return extract_pac_proxy(response.read().decode("utf-8", errors="replace"))
    except Exception as e:
        logger.warning("Could not read PAC file %s: %s", pac_url, e)
        return None


def detect_proxy_values():
    """
    Detect the system proxy. Returns (host, port) as strings, ('', '') when none is found.
    Order: PAC script (AutoConfigURL), static Windows proxy, HTTP(S)_PROXY environment.
    """
    try:
        pac_url = _pac_url_from_registry()
        if pac_url:
            host, port = parse_proxy_string(_proxy_from_pac(pac_url))
            if host:
                return host, port

        # getproxies() covers both the environment and the static registry proxy.
        system = urllib.request.getproxies()
        for scheme in ("https", "http"):
            host, port = parse_proxy_string(system.get(scheme))
            if host:
                return host, port
    except Exception as e:
        logger.warning("Proxy detection failed: %s", e)
    return "", ""


def get_proxy_dict(cfg=None):
    """Explicit proxy from settings, or None to fall back to the system defaults."""
    cfg = cfg if cfg is not None else config.load_config()
    return build_proxy_dict(cfg.get("proxy_url", ""), cfg.get("proxy_port", ""))


def build_ssl_context(cfg=None):
    """System trust store plus the user's CA bundle (corporate TLS-inspecting proxies)."""
    cfg = cfg if cfg is not None else config.load_config()
    context = ssl.create_default_context()
    ca_bundle = str(cfg.get("ca_bundle_path", "") or "").strip()
    if ca_bundle:
        if os.path.isfile(ca_bundle):
            try:
                context.load_verify_locations(cafile=ca_bundle)
            except Exception as e:
                logger.error("Could not load CA bundle %s: %s", ca_bundle, e)
        else:
            logger.error("Configured CA bundle not found: %s", ca_bundle)
    return context


def validate_ca_bundle(path):
    """Return None if the file is a loadable PEM/DER bundle, else an error message."""
    if not os.path.isfile(path):
        return "File not found."
    try:
        ssl.create_default_context().load_verify_locations(cafile=path)
        return None
    except Exception as e:
        return f"Not a valid certificate bundle: {e}"


def build_opener(cfg=None):
    cfg = cfg if cfg is not None else config.load_config()
    explicit = get_proxy_dict(cfg)
    # ProxyHandler() with no argument uses the environment / Windows static proxy.
    proxy_handler = urllib.request.ProxyHandler(explicit) if explicit else urllib.request.ProxyHandler()
    return urllib.request.build_opener(
        proxy_handler,
        urllib.request.HTTPSHandler(context=build_ssl_context(cfg)),
    )


def open_url(request, timeout=10, cfg=None):
    """urlopen() replacement that honours the configured proxy and CA bundle."""
    return build_opener(cfg).open(request, timeout=timeout)
