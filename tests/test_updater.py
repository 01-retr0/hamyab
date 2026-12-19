import http.server
import threading

import pytest

from updater import UpdateError, checker, installer

SHA = "a" * 64


def release_json(**extra):
    data = {"tag_name": "v0.5.0", "body": "notes", "html_url": "https://github.com/01-retr0/hamyab/releases/tag/v0.5.0",
            "assets": [{"name": "HamYab.exe", "digest": "sha256:" + SHA.upper(),
                        "browser_download_url": "https://github.com/01-retr0/hamyab/releases/download/v0.5.0/HamYab.exe"}]}
    data.update(extra)
    return data


def test_version_compare():
    assert checker.is_newer("0.4.1", "0.4.0")
    assert checker.is_newer("v0.10.0", "0.9.9")
    assert not checker.is_newer("0.4.0", "0.4.0")
    assert not checker.is_newer("0.3.9", "0.4.0")
    assert not checker.is_newer("nightly", "0.4.0")


def test_parse_release():
    release = checker.parse_release(release_json())
    assert release.version == "0.5.0"
    assert release.sha256 == SHA
    assert release.asset_url.endswith("/HamYab.exe")


def test_foreign_links_are_dropped():
    data = release_json(html_url="https://evil.example/x")
    data["assets"][0]["browser_download_url"] = "https://evil.example/HamYab.exe"
    release = checker.parse_release(data)
    assert release.asset_url is None
    assert release.page == "https://github.com/01-retr0/hamyab/releases"


def test_checksum_is_required():
    data = release_json()
    del data["assets"][0]["digest"]
    with pytest.raises(UpdateError):
        installer.expected_hash(checker.parse_release(data))


def test_replace_and_rollback(tmp_path, monkeypatch):
    exe, new = tmp_path / "HamYab.exe", tmp_path / "HamYab.exe.new"
    exe.write_bytes(b"old")
    new.write_bytes(b"new")
    installer.replace_running(new, exe)
    assert exe.read_bytes() == b"new" and installer.old_path(exe).read_bytes() == b"old"
    installer.cleanup_old(exe)
    assert not installer.old_path(exe).exists()

    new.write_bytes(b"newer")
    real, calls = installer.os.replace, []

    def flaky(src, dst):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("locked")
        real(src, dst)

    monkeypatch.setattr(installer.os, "replace", flaky)
    with pytest.raises(OSError):
        installer.replace_running(new, exe)
    assert exe.read_bytes() == b"new"  # rolled back


def test_download_progress_cancel_and_truncation(tmp_path):
    payload = b"x" * 200_000

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload) + (50 if self.path == "/short" else 0)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        seen = []
        installer.download(base + "/ok", tmp_path / "a", lambda d, t: seen.append((d, t)))
        assert (tmp_path / "a").read_bytes() == payload and seen[-1] == (200_000, 200_000)
        with pytest.raises(UpdateError, match="update_cancelled"):
            installer.download(base + "/ok", tmp_path / "b", cancelled=lambda: True)
        with pytest.raises(UpdateError, match="update_error_download"):
            installer.download(base + "/short", tmp_path / "c")
    finally:
        server.shutdown()
    assert installer.sha256_of(tmp_path / "a") == __import__("hashlib").sha256(payload).hexdigest()


class _Site:
    """A fake github.com: /releases/latest redirects to `target`."""

    def __init__(self, target):
        class Handler(http.server.BaseHTTPRequestHandler):
            def _respond(self):
                if self.path == "/01-retr0/hamyab/releases/latest" and target:
                    self.send_response(302)
                    self.send_header("Location", target)
                elif self.path.startswith("/01-retr0/hamyab/releases"):
                    self.send_response(200)
                else:
                    self.send_response(404)
                self.end_headers()

            do_HEAD = _respond
            do_GET = _respond

            def log_message(self, *args):
                pass

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def close(self):
        self.server.shutdown()


def test_web_fallback_when_api_is_unreachable(monkeypatch):
    site = _Site("/01-retr0/hamyab/releases/tag/v1.2.3")
    monkeypatch.setattr(checker, "WEB", site.url)
    monkeypatch.setattr(checker, "API", "http://127.0.0.1:1/blocked")
    try:
        release = checker.fetch_latest(timeout=5)
    finally:
        site.close()
    assert release.version == "1.2.3"
    assert release.asset_url.endswith("/releases/download/v1.2.3/HamYab.exe")
    assert release.checksum_url.endswith("/HamYab.exe.sha256") and release.sha256 is None


def test_no_release_and_both_down(monkeypatch):
    site = _Site("/01-retr0/hamyab/releases")  # GitHub's answer when there is no release
    monkeypatch.setattr(checker, "WEB", site.url)
    monkeypatch.setattr(checker, "API", "http://127.0.0.1:1/blocked")
    try:
        with pytest.raises(UpdateError, match="update_error_unavailable"):
            checker.fetch_latest(timeout=5)
    finally:
        site.close()
    monkeypatch.setattr(checker, "WEB", "http://127.0.0.1:1")
    with pytest.raises(UpdateError) as info:
        checker.fetch_latest(timeout=5)
    text = str(info.value)
    assert text.startswith("update_error_network: ") and "| api:" in text  # cause is visible