"""Finds the latest GitHub release. Works for public repositories only (no token in the app)."""
import json
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import unquote

from config import REPO, VERSION
from updater import UpdateError

WEB = "https://github.com"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "HamYab.exe"
_PREFIX = f"https://github.com/{REPO}/".lower()


@dataclass
class Release:
    version: str
    notes: str
    page: str
    asset_url: str | None
    sha256: str | None
    checksum_url: str | None


def open_url(url: str, timeout: float, accept: str = "*/*", method: str = "GET"):
    request = urllib.request.Request(
        url, method=method, headers={"User-Agent": f"HamYab/{VERSION}", "Accept": accept})
    return urllib.request.urlopen(request, timeout=timeout)


def parse_version(text: str) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", text)
    if not numbers:
        raise ValueError(text)
    return tuple(int(n) for n in numbers)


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
    """The technical cause rides along after the key so the user can report it."""
    return UpdateError(f"{key}: {type(exc).__name__}: {exc}")


def _key(error: UpdateError) -> str:
    return str(error).partition(": ")[0]


def _from_api(timeout: float) -> Release:
    try:
        with open_url(API, timeout, "application/vnd.github+json") as response:
            return parse_release(json.load(response))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("update_error_unavailable") from exc
        if exc.code in (403, 429):
            raise _fail("update_error_limit", exc) from exc
        raise _fail("update_error_network", exc) from exc
    except (OSError, ValueError, KeyError) as exc:
        raise _fail("update_error_network", exc) from exc


def _from_web(timeout: float) -> Release:
    """No API: /releases/latest on the normal site redirects to the newest tag."""
    root = f"{WEB}/{REPO}/"
    try:
        with open_url(root + "releases/latest", timeout, method="HEAD") as response:
            final = response.geturl()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("update_error_unavailable") from exc
        raise _fail("update_error_network", exc) from exc
    except OSError as exc:
        raise _fail("update_error_network", exc) from exc
    if not final.lower().startswith(root.lower()):  # e.g. a filtering page
        raise _fail("update_error_network", ValueError(f"unexpected redirect to {final}"))
    match = re.search(r"/releases/tag/([^/?#]+)$", final)
    if not match:
        raise UpdateError("update_error_unavailable")  # no release yet
    base = f"{root}releases/download/{match.group(1)}"
    return Release(version=unquote(match.group(1)).lstrip("vV"), notes="", page=final,
                   asset_url=f"{base}/{ASSET}", sha256=None,
                   checksum_url=f"{base}/{ASSET}.sha256")


def fetch_latest(timeout: float = 15) -> Release:
    try:
        return _from_api(timeout)
    except UpdateError as api_error:
        if _key(api_error) == "update_error_unavailable":
            raise  # the website would only say the same
        try:
            return _from_web(timeout)
        except UpdateError as web_error:
            if _key(web_error) == "update_error_unavailable":
                raise
            cause = str(api_error).partition(": ")[2]
            raise UpdateError(f"{web_error} | api: {cause}") from web_error
