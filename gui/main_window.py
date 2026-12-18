from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from config import CREDIT
from core.comparator import compare
from core.normalizer import Options
from excel.reader import ReadError, list_sheets, read_column
from excel.writer import write_result
from gui import theme
from gui.picker import ColumnPicker
from gui.results import ResultsPage
from localization.manager import tr

EXCEL_FILTER = "Excel (*.xlsx *.xlsm *.xltx *.xltm)"
SETUP, RESULTS = 1, 2


class Worker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, job, parent=None):
        super().__init__(parent)
        self.job = job

    def run(self):
        try:
            self.succeeded.emit(self.job())
        except (ReadError, ValueError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # last resort: show it instead of dying silently
            self.failed.emit(f"error_unknown: {exc}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.path = self.worker = self.result = None
        self.info = {}
        self.settings = QSettings("Noavaran", "ExcelComparator")
        self.dark = self.settings.value("dark", False, type=bool)
        self.last_dir = self.settings.value("last_dir", "", type=str)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle(tr("title"))
        self.setAcceptDrops(True)
        self.resize(1100, 720)
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)

        bar = QFrame()
        bar.setObjectName("topbar")
        name = QLabel(tr("title"))
        name.setObjectName("appName")
        self.file_label = QLabel()
        self.file_label.setObjectName("muted")
        self.open_button = QPushButton(tr("open"))
        self.reload_button = QPushButton(tr("reload"))
        self.reload_button.setEnabled(False)
        self.theme_button = QPushButton()
        header = QHBoxLayout(bar)
        header.setContentsMargins(20, 10, 20, 10)
        header.addWidget(name)
        header.addSpacing(16)
        header.addWidget(self.file_label, 1)
        for button in (self.open_button, self.reload_button, self.theme_button):
            header.addWidget(button)

        empty = QWidget()
        empty.setObjectName("page")
        self.drop = QPushButton(tr("drop_hint"))
        self.drop.setObjectName("drop")
        self.drop.setFixedSize(460, 200)
        QVBoxLayout(empty).addWidget(self.drop, alignment=Qt.AlignCenter)

        setup = QWidget()
        setup.setObjectName("page")
        self.side_a, self.side_b = ColumnPicker("a"), ColumnPicker("b")
        sides = QHBoxLayout()
        sides.setSpacing(16)
        sides.addWidget(self.side_a)
        sides.addWidget(self.side_b)
        self.match_numbers = QCheckBox(tr("match_text_numbers"))
        self.ignore_case = QCheckBox(tr("ignore_case"))
        self.match_numbers.setChecked(self.settings.value("match_numbers", False, type=bool))
        self.ignore_case.setChecked(self.settings.value("ignore_case", False, type=bool))
        swap = QPushButton(tr("swap"))
        run = QPushButton(f"{tr('run')}   Ctrl+Enter")
        run.setObjectName("primary")
        run.setMinimumSize(160, 38)
        actions = QHBoxLayout()
        actions.addWidget(self.match_numbers)
        actions.addSpacing(20)
        actions.addWidget(self.ignore_case)
        actions.addStretch()
        actions.addWidget(swap)
        actions.addWidget(run)
        setup_layout = QVBoxLayout(setup)
        setup_layout.setContentsMargins(20, 16, 20, 16)
        setup_layout.addLayout(sides, 1)
        setup_layout.addLayout(actions)

        self.results = ResultsPage()
        self.pages = QStackedWidget()
        for page in (empty, setup, self.results):
            self.pages.addWidget(page)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(4)
        self.progress.setTextVisible(False)
        self.progress.hide()
        footer = QLabel(CREDIT)
        footer.setObjectName("footer")
        footer.setLayoutDirection(Qt.LeftToRight)
        footer.setAlignment(Qt.AlignCenter)

        root = QWidget()
        root.setObjectName("page")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(bar)
        layout.addWidget(self.progress)
        layout.addWidget(self.pages, 1)
        layout.addWidget(footer)
        self.setCentralWidget(root)

        self.open_button.clicked.connect(self.choose_file)
        self.drop.clicked.connect(self.choose_file)
        self.reload_button.clicked.connect(self.reload_file)
        self.theme_button.clicked.connect(self.toggle_theme)
        swap.clicked.connect(self.swap_sides)
        run.clicked.connect(self.run_compare)
        self.results.back.connect(lambda: self.pages.setCurrentIndex(SETUP))
        self.results.export.connect(self.save_result)
        for keys, action in (
                ("Ctrl+O", self.choose_file), ("Ctrl+S", self.save_result),
                ("Ctrl+Return", self.run_compare), ("Ctrl+Enter", self.run_compare),
                ("Ctrl+F", self.focus_search), ("Ctrl+R", self.reload_file),
                ("Esc", self.go_back)):
            QShortcut(QKeySequence(keys), self, activated=action)
        self.apply_theme()

    # theme and small dialogs

    def apply_theme(self):
        theme.apply(QApplication.instance(), self.dark)
        self.theme_button.setText(tr("theme_light" if self.dark else "theme_dark"))
        for side in (self.side_a, self.side_b):
            side.paint()

    def toggle_theme(self):
        self.dark = not self.dark
        self.settings.setValue("dark", self.dark)
        self.apply_theme()

    # shortcuts

    def focus_search(self):
        if self.pages.currentIndex() == RESULTS:
            self.results.search.setFocus()
            self.results.search.selectAll()

    def go_back(self):
        if self.pages.currentIndex() == RESULTS and not self.worker:
            self.pages.setCurrentIndex(SETUP)

    # files

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = event.mimeData().urls()[0].toLocalFile()
        if path:
            self.load_file(path)

    def choose_file(self):
        if self.worker:
            return
        path, _ = QFileDialog.getOpenFileName(self, tr("open"), self.last_dir, EXCEL_FILTER)
        if path:
            self.load_file(path)

    def load_file(self, path):
        if self.worker:
            return
        try:
            sheets = list_sheets(path)
            self.side_a.load(path, sheets, 0)
            self.side_b.load(path, sheets, 1)
        except Exception as exc:
            self.path = self.result = None
            self.file_label.clear()
            self.reload_button.setEnabled(False)
            self.pages.setCurrentIndex(0)
            self.show_error(str(exc) if isinstance(exc, ReadError) else f"error_unknown: {exc}")
            return False
        self.path, self.result = Path(path), None
        self.last_dir = str(self.path.parent)
        self.settings.setValue("last_dir", self.last_dir)
        self.file_label.setText(self.path.name)
        self.reload_button.setEnabled(True)
        self.pages.setCurrentIndex(SETUP)
        return True

    def reload_file(self):
        """Re-read the file after editing it in Excel, keeping the chosen columns."""
        if not self.path or self.worker:
            return
        states = self.side_a.state(), self.side_b.state()
        if self.load_file(self.path):
            self.side_a.restore(states[0])
            self.side_b.restore(states[1])

    def swap_sides(self):
        a, b = self.side_a.state(), self.side_b.state()
        self.side_a.restore(b)
        self.side_b.restore(a)

    # work

    def start(self, job, on_success):
        self.set_busy(True)
        self.worker = Worker(job, self)
        self.worker.succeeded.connect(on_success)
        self.worker.failed.connect(self.show_error)
        self.worker.finished.connect(self.finish)
        self.worker.start()

    def run_compare(self):
        if self.worker or not self.path or self.pages.currentIndex() != SETUP:
            return
        source = self.path
        a, b = self.side_a.selection(), self.side_b.selection()
        if not a[1] or not b[1]:
            return
        self.settings.setValue("match_numbers", self.match_numbers.isChecked())
        self.settings.setValue("ignore_case", self.ignore_case.isChecked())
        options = Options(self.match_numbers.isChecked(), self.ignore_case.isChecked())
        self.info = {"a": f"{self.side_a.title()} - {a[0]}",
                     "b": f"{self.side_b.title()} - {b[0]}"}
        self.start(
            lambda: compare(read_column(source, *a), read_column(source, *b), options),
            self.show_result)

    def show_result(self, result):
        self.result = result
        self.results.show_result(result, (self.side_a.title(), self.side_b.title()))
        self.pages.setCurrentIndex(RESULTS)

    def save_result(self):
        if self.worker or self.pages.currentIndex() != RESULTS:
            return
        source, result, info = self.path, self.result, self.info
        suggestion = str(source.with_name(f"{source.stem}_{tr('file_suffix')}.xlsx"))
        target, _ = QFileDialog.getSaveFileName(self, tr("save"), suggestion, "Excel (*.xlsx)")
        if not target:
            return
        self.start(
            lambda: write_result(result, target, source, info),
            lambda path: QTimer.singleShot(0, lambda: self.saved(path)))

    def saved(self, path):
        box = QMessageBox(QMessageBox.Information, tr("title"),
                          f"{tr('done')}:\n{path}", parent=self)
        open_file = box.addButton(tr("open_file"), QMessageBox.AcceptRole)
        open_folder = box.addButton(tr("open_folder"), QMessageBox.ActionRole)
        box.addButton(tr("close"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is open_file:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        elif box.clickedButton() is open_folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    def set_busy(self, busy):
        for widget in (self.pages, self.open_button, self.reload_button):
            widget.setEnabled(not busy)
        self.progress.setVisible(busy)

    def finish(self):
        self.set_busy(False)
        self.reload_button.setEnabled(self.path is not None)
        self.worker.deleteLater()
        self.worker = None

    def show_error(self, message):
        key, _, detail = message.partition(": ")
        QMessageBox.warning(self, tr("title"), f"{tr(key)} {detail}".strip())

    def closeEvent(self, event):
        if self.worker:
            event.ignore()  # do not kill a running job
        else:
            self.settings.setValue("geometry", self.saveGeometry())
            event.accept()
