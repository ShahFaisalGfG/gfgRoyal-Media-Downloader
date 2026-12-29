"""The app's own web requests (lyrics, thumbnails, tool downloads) through the proxy set in
Preferences > Network, as downloads go through it.

The standard library speaks HTTP proxies only: with a SOCKS proxy chosen (which downloads use),
these requests follow Windows' proxy settings instead. The app's updater keeps Windows' settings too.
"""

from __future__ import annotations

import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from typing import Any
from urllib.parse import urlsplit

# The Chromium the requests name at least: raise it with a release. Codeberg, for one, refuses old ones.
_CHROMIUM = 159
# Where WebView2, the Browser's own Chromium, writes its version; Windows keeps it up to date.
_WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def _installed_chromium() -> int:
    """The major version of this PC's WebView2; 0 without one."""
    if sys.platform != "win32":
        return 0
    import winreg  # Windows only
    for root, software in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"), (winreg.HKEY_CURRENT_USER, "Software")):
        try:
            with winreg.OpenKey(root, rf"{software}\{_WEBVIEW2}") as key:
                return int(str(winreg.QueryValueEx(key, "pv")[0]).partition(".")[0])
        except (OSError, ValueError):  # not installed there
            continue
    return 0


# Chromium on Windows: content sites refuse requests from Python's own or from app-named UAs.
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              f"Chrome/{max(_CHROMIUM, _installed_chromium())}.0.0.0 Safari/537.36")

# The proxy chosen in the app ("" when none): set by the app when Preferences change, and by the
# command line from --proxy.
_proxy = ""


def use_proxy(proxy: str) -> None:
    """Send the app's own requests through this proxy ("" for Windows' proxy settings)."""
    global _proxy
    _proxy = proxy.strip()


def proxy_handler() -> urllib.request.ProxyHandler:
    """The chosen HTTP proxy, or Windows' proxy settings when there is none (or it is a SOCKS one)."""
    if urlsplit(_proxy).scheme.lower() in ("http", "https"):
        return urllib.request.ProxyHandler({"http": _proxy, "https": _proxy})
    return urllib.request.ProxyHandler()


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    """Refuses a redirect to anything but HTTPS before following it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102 - urllib's hook
        if urlsplit(newurl).scheme != "https":
            raise urllib.error.URLError(f"redirected away from HTTPS to {urlsplit(newurl).hostname or newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(request: urllib.request.Request | str, timeout: float, https_only: bool = True,
             redirects: urllib.request.HTTPRedirectHandler | None = None, cookies: CookieJar | None = None) -> Any:
    """Open a request through the app's proxy. With `https_only` (the default) the address and every
    redirect must be HTTPS; `redirects` replaces that check with a stricter one of the caller's.
    `cookies` go to the sites they belong to, and nowhere else."""
    url = request.full_url if isinstance(request, urllib.request.Request) else request
    if https_only and urlsplit(url).scheme != "https":
        raise urllib.error.URLError(f"only HTTPS addresses are opened, not {url}")
    handler = redirects or (_HttpsOnly() if https_only else urllib.request.HTTPRedirectHandler())
    handlers = [proxy_handler(), handler, *([urllib.request.HTTPCookieProcessor(cookies)] if cookies is not None else [])]
    return urllib.request.build_opener(*handlers).open(request, timeout=timeout)
