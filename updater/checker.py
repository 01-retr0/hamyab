"""Finds the latest GitHub release. Works for public repositories only (no token in the app)."""
import json
import os
import re
import socket
import ssl
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import unquote

from config import REPO, VERSION
from updater import UpdateError

try:
    import certifi
    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()

WEB = "https://github.com"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "HamYab.exe"
_PREFIX = f"https://github.com/{REPO}/".lower()

_STAGE_RANK = {"dev": 0, "a": 1, "alpha": 1, "b": 2, "beta": 2, "c": 3, "rc": 3, "pre": 3, "preview": 3}
_STAGE_RE = re.compile(r"[-_.]?(preview|alpha|beta|dev|pre|rc|a|b|c)(?![a-z])[-_.]?(\d*)", re.I)
_FINAL = max(_STAGE_RANK.values()) + 1


@dataclass
class Release:
    version: str
    notes: str
    page: str
    asset_url: str | None
    sha256: str | None
    checksum_url: str | None


def open_url(url: str, timeout: float, accept: str = "*/*", method: str = "GET", proxy: str | None = None):
    proxy = proxy or os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
    handlers = [urllib.request.HTTPSHandler(context=SSL_CONTEXT)]
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(
        url, method=method, headers={"User-Agent": f"HamYab/{VERSION}", "Accept": accept})
    return opener.open(request, timeout=timeout)


def parse_version(text: str) -> tuple:
    s = str(text).strip().lstrip("vV")
    m = re.match(r"(\d+(?:\.\d+)*)(.*)$", s, re.S)
    if not m:
        raise ValueError(text)
    nums = [int(n) for n in m.group(1).split(".")]
    while nums and nums[-1] == 0:
        nums.pop()
    rest = m.group(2).split("+", 1)[0]
    st = _STAGE_RE.match(rest)
    if not st:
        return (tuple(nums), _FINAL, 0)
    return (tuple(nums), _STAGE_RANK[st.group(1).lower()], int(st.group(2) or 0))


def is_newer(remote: str, local: str = VERSION) -> bool:
    try:
        return parse_version(remote) > parse_version(local)
    except ValueError:
        return False


def can_self_update() -> bool:
    """Replacing the running file is only implemented for the packaged Windows exe."""
    return bool(getattr(sys, "frozen", False)) and sys.platform == "win32"


def _ours(url) -> str | None:
    """Only links into our own repository are ever followed."""
    return url if isinstance(url, str) and url.lower().startswith(_PREFIX) else None


def parse_release(data: dict) -> Release:
    assets = {a.get("name"): a for a in data.get("assets", []) if isinstance(a, dict)}
    exe, checksum = assets.get(ASSET), assets.get(ASSET + ".sha256")
    digest = (exe or {}).get("digest") or ""
    return Release(
        version=str(data["tag_name"]).lstrip("vV"),
        notes=str(data.get("body") or ""),
        page=_ours(data.get("html_url")) or f"https://github.com/{REPO}/releases",
        asset_url=_ours((exe or {}).get("browser_download_url")),
        sha256=digest[7:].lower() if digest.startswith("sha256:") else None,
        checksum_url=_ours((checksum or {}).get("browser_download_url")),
    )


def _fail(key: str, exc: Exception) -> UpdateError:
    return UpdateError(f"{key}: {type(exc).__name__}: {exc}")


def _key(error: UpdateError) -> str:
    return str(error).partition(": ")[0]


def _classify_net_error(exc: Exception) -> str:
    if isinstance(exc, ssl.SSLError):
        return "update_error_ssl"
    if isinstance(exc, socket.gaierror):
        return "update_error_dns"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, ssl.SSLError):
            return "update_error_ssl"
        if isinstance(reason, socket.gaierror):
            return "update_error_dns"
    return "update_error_network"


def _from_api(timeout: float, proxy: str | None = None) -> Release:
    try:
        with open_url(API, timeout, "application/vnd.github+json", proxy=proxy) as response:
            return parse_release(json.load(response))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("update_error_unavailable") from exc
        if exc.code in (403, 429):
            raise _fail("update_error_limit", exc) from exc
        raise _fail("update_error_network", exc) from exc
    except (OSError, ValueError, KeyError, urllib.error.URLError) as exc:
        raise _fail(_classify_net_error(exc), exc) from exc


def _from_web(timeout: float, proxy: str | None = None) -> Release:
    root = f"{WEB}/{REPO}/"
    try:
        with open_url(root + "releases/latest", timeout, method="HEAD", proxy=proxy) as response:
            final = response.geturl()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("update_error_unavailable") from exc
        raise _fail("update_error_network", exc) from exc
    except (OSError, ValueError, urllib.error.URLError) as exc:
        raise _fail(_classify_net_error(exc), exc) from exc
    if not final.lower().startswith(root.lower()):
        raise _fail("update_error_network", ValueError(f"unexpected redirect to {final}"))
    match = re.search(r"/releases/tag/([^/?#]+)$", final)
    if not match:
        raise UpdateError("update_error_unavailable")
    base = f"{root}releases/download/{match.group(1)}"
    return Release(version=unquote(match.group(1)).lstrip("vV"), notes="", page=final,
                   asset_url=f"{base}/{ASSET}", sha256=None,
                   checksum_url=f"{base}/{ASSET}.sha256")


def fetch_latest(timeout: float = 15, proxy: str | None = None) -> Release:
    try:
        return _from_api(timeout, proxy=proxy)
    except UpdateError as api_error:
        if _key(api_error) in ("update_error_unavailable", "update_error_ssl", "update_error_dns"):
            raise
        try:
            return _from_web(timeout, proxy=proxy)
        except UpdateError as web_error:
            if _key(web_error) == "update_error_unavailable":
                raise
            cause = str(api_error).partition(": ")[2]
            raise UpdateError(f"{web_error} | api: {cause}") from web_error