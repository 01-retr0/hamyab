import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from config import CREDIT, PROFILE_URL, VERSION
from core.comparator import compare
from core.normalizer import Options
from excel.reader import ReadError, list_sheets, read_column
from excel.writer import write_result
from gui import theme
from gui.picker import ColumnPicker
from gui.results import ResultsPage
from gui.update import UpdateController
from gui.workers import Worker
from localization.manager import is_rtl, set_language, tr
from updater import installer


class ClickableLabel(QLabel):
    clicked = Signal()

    def __init__(self, text):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()


EXCEL_FILTER = "Excel (*.xlsx *.xlsm *.xltx *.xltm)"
SETUP, RESULTS = 1, 2


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.path = self.worker = self.result = None
        self.info = {}
        self.settings = QSettings("Noavaran", "ExcelComparator")
        set_language(self.settings.value("language", "fa", type=str))
        self.dark = self.settings.value("dark", False, type=bool)
        self.last_dir = self.settings.value("last_dir", "", type=str)
        self.setAcceptDrops(True)
        self.resize(1100, 720)
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)

        bar = QFrame()
        bar.setObjectName("topbar")
        self.name_label = QLabel()
        self.name_label.setObjectName("appName")
        self.file_label = QLabel()
        self.file_label.setObjectName("muted")
        display_version = "dev" if not getattr(sys, "frozen", False) else VERSION
        self.version_label = QLabel(f"v{display_version}")
        self.version_label.setObjectName("muted")
        self.open_button = QPushButton()
        self.reload_button = QPushButton()
        self.reload_button.setEnabled(False)
        self.theme_button = QPushButton()
        self.language_button = QPushButton()
        self.update_button = QPushButton()
        header = QHBoxLayout(bar)
        header.setContentsMargins(20, 10, 20, 10)
        header.addWidget(self.name_label)
        header.addSpacing(8)
        header.addWidget(self.version_label)
        header.addSpacing(16)
        header.addWidget(self.file_label, 1)
        for button in (self.open_button, self.reload_button, self.update_button,
                       self.theme_button, self.language_button):
            header.addWidget(button)

        empty = QWidget()
        empty.setObjectName("page")
        self.drop = QPushButton()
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
        self.match_numbers, self.ignore_case = QCheckBox(), QCheckBox()
        self.match_numbers.setChecked(self.settings.value("match_numbers", False, type=bool))
        self.ignore_case.setChecked(self.settings.value("ignore_case", False, type=bool))
        self.swap_button = QPushButton()
        self.run_button = QPushButton()
        self.run_button.setObjectName("primary")
        self.run_button.setMinimumSize(160, 38)
        actions = QHBoxLayout()
        actions.addWidget(self.match_numbers)
        actions.addSpacing(20)
        actions.addWidget(self.ignore_case)
        actions.addStretch()
        actions.addWidget(self.swap_button)
        actions.addWidget(self.run_button)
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
        footer = ClickableLabel(CREDIT)
        footer.setToolTip(PROFILE_URL)
        footer.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(PROFILE_URL)))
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

        # Accept drops anywhere inside the window, including over child widgets.
        for widget in (self.drop, self.pages):
            widget.setAcceptDrops(True)
            widget.installEventFilter(self)

        self.updates = UpdateController(self)
        self.open_button.clicked.connect(self.choose_file)
        self.drop.clicked.connect(self.choose_file)
        self.reload_button.clicked.connect(self.reload_file)
        self.update_button.clicked.connect(lambda: self.updates.check(silent=False))
        self.theme_button.clicked.connect(self.toggle_theme)
        self.language_button.clicked.connect(self.toggle_language)
        self.swap_button.clicked.connect(self.swap_sides)
        self.run_button.clicked.connect(self.run_compare)
        self.results.back.connect(lambda: self.pages.setCurrentIndex(SETUP))
        self.results.export.connect(self.save_result)
        for keys, action in (
                ("Ctrl+O", self.choose_file), ("Ctrl+S", self.save_result),
                ("Ctrl+Return", self.run_compare), ("Ctrl+Enter", self.run_compare),
                ("Ctrl+F", self.focus_search), ("Ctrl+R", self.reload_file),
                ("Esc", self.go_back)):
            QShortcut(QKeySequence(keys), self, activated=action)
        self.apply_theme()
        self.retranslate()

        if getattr(sys, "frozen", False):  # never touch the network from a source checkout
            installer.cleanup_old()
            QTimer.singleShot(1500, lambda: self.updates.check(silent=True))

    # theme and language

    def apply_theme(self):
        theme.apply(QApplication.instance(), self.dark)
        for side in (self.side_a, self.side_b):
            side.paint()
        self.retranslate_theme_button()

    def retranslate_theme_button(self):
        self.theme_button.setText(tr("theme_light" if self.dark else "theme_dark"))

    def toggle_theme(self):
        self.dark = not self.dark
        self.settings.setValue("dark", self.dark)
        self.apply_theme()

    def toggle_language(self):
        code = "en" if is_rtl() else "fa"
        set_language(code)
        self.settings.setValue("language", code)
        self.retranslate()

    def retranslate(self):
        QApplication.instance().setLayoutDirection(
            Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self.setWindowTitle(tr("title"))
        self.name_label.setText(tr("title"))
        self.open_button.setText(tr("open"))
        self.reload_button.setText(tr("reload"))
        self.update_button.setText(tr("check_update"))
        self.language_button.setText("English" if is_rtl() else "فارسی")
        self.retranslate_theme_button()
        self.drop.setText(tr("drop_hint"))
        self.match_numbers.setText(tr("match_text_numbers"))
        self.ignore_case.setText(tr("ignore_case"))
        self.swap_button.setText(tr("swap"))
        self.run_button.setText(f"{tr('run')}   Ctrl+Enter")
        self.side_a.retranslate()
        self.side_b.retranslate()
        self.results.retranslate()

    # shortcuts

    def focus_search(self):
        if self.pages.currentIndex() == RESULTS:
            self.results.search.setFocus()
            self.results.search.selectAll()

    def go_back(self):
        if self.pages.currentIndex() == RESULTS and not self.worker:
            self.pages.setCurrentIndex(SETUP)

    # drag and drop

    def eventFilter(self, obj, event):
        if obj in (self.drop, self.pages):
            if event.type() == QEvent.DragEnter:
                self.dragEnterEvent(event)
                return True
            if event.type() == QEvent.Drop:
                self.dropEvent(event)
                return True
        return super().eventFilter(obj, event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path:
                self.load_file(path)
                event.acceptProposedAction()

    # files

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
            self.show_error(str(exc) if isinstance(exc, ReadError)
                            else f"error_unknown: {exc}")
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
        for widget in (self.pages, self.open_button, self.reload_button,
                       self.language_button, self.update_button):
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