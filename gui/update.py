"""Update flow: check -> offer -> download + verify -> swap the exe -> restart."""
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

from config import VERSION
from gui.workers import Worker
from localization.manager import tr
from updater import UpdateError, checker, installer


class DownloadWorker(QThread):
    progress = Signal(int, int)
    succeeded = Signal()
    failed = Signal(str)

    def __init__(self, release, target, parent=None):
        super().__init__(parent)
        self.release, self.target, self._cancel = release, target, False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            expected = installer.expected_hash(self.release)  # fail before downloading 100 MB
            installer.download(self.release.asset_url, self.target,
                               self.progress.emit, lambda: self._cancel)
            if installer.sha256_of(self.target) != expected:
                raise UpdateError("update_error_checksum")
            self.succeeded.emit()
        except UpdateError as exc:
            installer.discard(self.target)
            self.failed.emit(str(exc))
        except Exception:
            installer.discard(self.target)
            self.failed.emit("update_error_download")


class UpdateController(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.check_thread = self.download_thread = self.progress = None
        self.silent = True

    def check(self, silent=False):
        if self.check_thread or self.download_thread:
            return
        self.silent = silent
        self.check_thread = Worker(checker.fetch_latest, self)
        self.check_thread.succeeded.connect(self.checked)
        self.check_thread.failed.connect(self.check_failed)
        self.check_thread.finished.connect(self.check_done)
        self.check_thread.start()

    def check_done(self):
        self.check_thread.deleteLater()
        self.check_thread = None

    def check_failed(self, key):
        if not self.silent:  # a failed background check must never nag the user
            self.window.show_error(key)

    def checked(self, release):
        if checker.is_newer(release.version):
            self.offer(release)
        elif not self.silent:
            QMessageBox.information(self.window, tr("update_title"), tr("update_latest"))

    def offer(self, release):
        window = self.window
        direct = checker.can_self_update() and release.asset_url
        box = QMessageBox(
            QMessageBox.Information, tr("update_title"),
            tr("update_available").format(
                new=f"\u200e{release.version}\u200e", current=f"\u200e{VERSION}\u200e"),
            parent=window)
        if release.notes.strip():
            box.setDetailedText(release.notes)
        go = box.addButton(tr("update_install" if direct else "update_open_page"),
                           QMessageBox.AcceptRole)
        box.addButton(tr("update_later"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not go:
            return
        if direct:
            self.install(release)
        else:
            QDesktopServices.openUrl(QUrl(release.page))

    def install(self, release):
        window = self.window
        if window.worker:
            QMessageBox.information(window, tr("update_title"), tr("update_busy"))
            return
        target = installer.staging_path()
        self.progress = QProgressDialog(tr("update_downloading"), tr("cancel"), 0, 100, window)
        self.progress.setWindowModality(Qt.WindowModal)
        self.progress.setMinimumDuration(0)
        self.progress.setAutoClose(False)
        self.progress.setAutoReset(False)
        job = self.download_thread = DownloadWorker(release, target, self)
        job.progress.connect(self.show_progress)
        job.succeeded.connect(lambda: self.downloaded(target))
        job.failed.connect(self.download_failed)
        job.finished.connect(self.download_done)
        self.progress.canceled.connect(job.cancel)
        job.start()
        self.progress.show()

    def show_progress(self, done, total):
        if total:
            self.progress.setValue(min(done * 100 // total, 100))
        else:
            self.progress.setRange(0, 0)

    def download_done(self):
        self.progress.canceled.disconnect()
        self.progress.close()
        self.progress.deleteLater()
        self.progress = None
        self.download_thread.deleteLater()
        self.download_thread = None

    def download_failed(self, key):
        if key != "update_cancelled":
            self.window.show_error(key)

    def downloaded(self, target):
        try:
            installer.replace_running(target)
        except OSError:
            installer.discard(target)
            self.window.show_error("update_error_permission")
            return
        QMessageBox.information(self.window, tr("update_title"), tr("update_done"))
        installer.restart()
        self.window.close()
        QApplication.quit()
