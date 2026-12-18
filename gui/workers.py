from PySide6.QtCore import QThread, Signal

from excel.reader import ReadError


class Worker(QThread):
    """Runs job() off the UI thread. Expected failures carry a localization key."""
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, job, parent=None):
        super().__init__(parent)
        self.job = job

    def run(self):
        try:
            self.succeeded.emit(self.job())
        except (ReadError, ValueError) as exc:  # UpdateError is a ValueError
            self.failed.emit(str(exc))
        except Exception as exc:  # last resort: show it instead of dying silently
            self.failed.emit(f"error_unknown: {exc}")
