"""Download, verify and swap the running exe. Windows lets a running exe be renamed, not deleted."""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

from updater import UpdateError
from updater.checker import Release, open_url

CHUNK = 1 << 16


def _exe(exe=None) -> Path:
    return Path(exe or sys.executable)


def staging_path(exe=None) -> Path:
    exe = _exe(exe)
    return exe.with_name(exe.name + ".new")


def old_path(exe=None) -> Path:
    exe = _exe(exe)
    return exe.with_name(exe.name + ".old")


def discard(path) -> None:
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def cleanup_old(exe=None) -> None:
    """Called at startup: remove leftovers of the previous update."""
    discard(old_path(exe))
    discard(staging_path(exe))


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def expected_hash(release: Release) -> str:
    """Refuse to install anything that cannot be checked."""
    if release.sha256:
        return release.sha256
    if release.checksum_url:
        try:
            with open_url(release.checksum_url, 15) as response:
                text = response.read(1024).decode("ascii", "ignore")
        except (OSError, ValueError) as exc:
            raise UpdateError("update_error_checksum") from exc
        match = re.match(r"\s*([0-9a-fA-F]{64})", text)
        if match:
            return match.group(1).lower()
    raise UpdateError("update_error_checksum")


def download(url, dest, progress=None, cancelled=lambda: False) -> None:
    try:
        with open_url(url, 30) as response, open(dest, "wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if cancelled():
                    raise UpdateError("update_cancelled")
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except PermissionError as exc:
        raise UpdateError("update_error_permission") from exc
    except OSError as exc:
        raise UpdateError("update_error_download") from exc
    if total and done != total:
        raise UpdateError("update_error_download")


def replace_running(new, exe=None) -> None:
    """exe -> exe.old, new -> exe. Rolls back if the second step fails."""
    exe, old = _exe(exe), old_path(exe)
    discard(old)
    os.replace(exe, old)
    try:
        os.replace(new, exe)
    except OSError:
        os.replace(old, exe)
        raise


def restart(exe=None) -> None:
    # Without this a onefile exe started from a onefile exe reuses the old unpack folder.
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    subprocess.Popen([str(_exe(exe))], env=env, close_fds=True, creationflags=flags)
