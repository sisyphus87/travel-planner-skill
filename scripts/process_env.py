"""Minimal inherited environment for local helpers. Callers pass service secrets explicitly."""
import os

_BASE = frozenset("""
HOME PATH USER LOGNAME SHELL LANG LC_ALL LC_CTYPE TMPDIR TMP TEMP TZ
XDG_CONFIG_HOME XDG_CACHE_HOME XDG_RUNTIME_DIR XDG_DATA_HOME
HTTP_PROXY HTTPS_PROXY ALL_PROXY NO_PROXY http_proxy https_proxy all_proxy no_proxy
SSL_CERT_FILE SSL_CERT_DIR REQUESTS_CA_BUNDLE CURL_CA_BUNDLE NODE_EXTRA_CA_CERTS
__CF_USER_TEXT_ENCODING
""".split())
_EXTRA = {
    "python": "PYTHONPATH PYTHONHOME VIRTUAL_ENV PYTHONDONTWRITEBYTECODE",
    "node": "NODE_PATH",
    "browser": "PLAYWRIGHT_BROWSERS_PATH CHROME_PATH DISPLAY WAYLAND_DISPLAY",
    "xhs": "XHS_SYSTEM_CHROME",
    "github": "GH_CONFIG_DIR GH_TOKEN GITHUB_TOKEN SSH_AUTH_SOCK",
}


def child_env(*purposes):
    names = _BASE.union(*(_EXTRA[name].split() for name in purposes))
    return {k: v for k, v in os.environ.items() if k in names}
