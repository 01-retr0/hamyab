"""Result page: filter strip, side-by-side table, near matches."""
from PySide6.QtCore import QAbstractTableModel, QSortFilterProxyModel, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QStackedWidget, QTableView, QVBoxLayout, QWidget,
)

from core.matching import pair_rows, suggest
from core.normalizer import clean_text
from gui import theme
from localization.manager import comma, en, fa, tr

FILTERS = ("all", "common", "only_a", "only_b", "duplicate", "near")
COLUMNS = 5


def _rows(numbers):
    return fa(comma().join(map(str, numbers)))


class TableModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.headers, self.rows, self.meta = [""] * COLUMNS, [], []

    def reset(self, rows, meta):
        """meta holds (status, tags) for each row."""
        self.beginResetModel()
        self.rows, self.meta = rows, meta
        self.endResetModel()

    def set_headers(self, headers):
        self.headers = headers
        self.headerDataChanged.emit(Qt.Horizontal, 0, COLUMNS - 1)

    def rowCount(self, parent=None):
        return len(self.rows)

    def columnCount(self, parent=None):
        return COLUMNS

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.headers[section]

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            return self.rows[index.row()][index.column()]
        if role == Qt.TextAlignmentRole:
            return Qt.AlignCenter
        status = self.meta[index.row()][0]
        # Only the status column carries colour.
        if status and index.column() == 2:
            if role == Qt.ForegroundRole:
                return QColor(theme.colors[status])
            if role == Qt.BackgroundRole:
                tint = QColor(theme.colors[status])
                tint.setAlpha(28)
                return tint


class Filter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.tag, self.text = "all", ""

    def apply(self, tag=None, text=None):
        if tag is not None:
            self.tag = tag
        if text is not None:
            self.text = clean_text(text).casefold()
        self.invalidate()

    def lessThan(self, left, right):
        a, b = str(left.data() or ""), str(right.data() or "")
        try:
            return float(en(a)) < float(en(b))  # 999 sorts before 1002
        except ValueError:
            return a.casefold() < b.casefold()

    def filterAcceptsRow(self, row, parent):
        model = self.sourceModel()
        if self.tag != "all" and self.tag not in model.meta[row][1]:
            return False
        # clean_text folds Persian digits, so either keyboard layout works.
        return not self.text or any(
            self.text in clean_text(str(v)).casefold() for v in model.rows[row])


def _view(model):
    proxy = Filter()
    proxy.setSourceModel(model)
    view = QTableView()
    view.setModel(proxy)
    view.setSortingEnabled(True)
    view.sortByColumn(-1, Qt.AscendingOrder)
    view.setSelectionBehavior(QTableView.SelectRows)
    view.setShowGrid(False)
    view.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    view.verticalHeader().hide()
    view.verticalHeader().setDefaultSectionSize(34)
    return view, proxy


class ResultsPage(QWidget):
    back = Signal()
    export = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.result = self.titles = None
        self.pairs, self.near = [], []
        self.heading = QLabel()
        self.heading.setObjectName("heading")
        self.back_button = QPushButton()
        self.export_button = QPushButton()
        self.export_button.setObjectName("primary")
        top = QHBoxLayout()
        top.addWidget(self.heading, 1)
        top.addWidget(self.back_button)
        top.addWidget(self.export_button)

        strip = QHBoxLayout()
        strip.setSpacing(0)
        group = QButtonGroup(self)
        self.buttons = {}
        for name in FILTERS:
            button = QPushButton()
            button.setObjectName("filter")
            button.setCheckable(True)
            button.clicked.connect(lambda _, n=name: self.show_filter(n))
            group.addButton(button)
            self.buttons[name] = button
            strip.addWidget(button)
        strip.addStretch()
        self.copy_button = QPushButton()
        self.copy_button.clicked.connect(lambda: self.copy_rows())
        strip.addWidget(self.copy_button)
        self.search = QLineEdit()
        self.search.setFixedWidth(240)
        strip.addWidget(self.search)

        self.model, self.near_model = TableModel(), TableModel()
        view, self.proxy = _view(self.model)
        near_view, self.near_proxy = _view(self.near_model)
        self.stack = QStackedWidget()
        self.stack.addWidget(view)
        self.stack.addWidget(near_view)

        self.count = QLabel()
        self.count.setObjectName("muted")
        self.note = QLabel()
        self.note.setObjectName("muted")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 12)
        layout.addLayout(top)
        layout.addLayout(strip)
        layout.addWidget(self.stack, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(self.count)
        bottom.addStretch()
        bottom.addWidget(self.note)
        layout.addLayout(bottom)

        self.back_button.clicked.connect(self.back)
        self.export_button.clicked.connect(self.export)
        self.search.textChanged.connect(self.filter_text)
        shortcut = QShortcut(QKeySequence.Copy, self.stack)
        shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        shortcut.activated.connect(lambda: self.copy_rows(True))
        self.retranslate()

    def retranslate(self):
        self.back_button.setText(tr("back"))
        self.export_button.setText(tr("save"))
        self.copy_button.setText(tr("copy"))
        self.search.setPlaceholderText(tr("search"))
        self.model.set_headers(
            [tr("value_a"), tr("row_a"), tr("state"), tr("value_b"), tr("row_b")])
        self.near_model.set_headers(
            [tr("value_a"), tr("row_a"), tr("difference"), tr("value_b"), tr("row_b")])
        for name, button in self.buttons.items():
            button.setText(tr("tab_near" if name == "near" else name))
        if self.result is not None:
            self.render()

    def filter_text(self, text):
        self.proxy.apply(text=text)
        self.near_proxy.apply(text=text)
        self.update_count()

    def show_filter(self, name):
        self.buttons[name].setChecked(True)
        self.stack.setCurrentIndex(1 if name == "near" else 0)
        if name != "near":
            self.proxy.apply(tag=name)
        self.update_count()

    def current(self):
        if self.stack.currentIndex() == 1:
            return self.near_model, self.near_proxy, self.stack.currentWidget()
        return self.model, self.proxy, self.stack.currentWidget()

    def update_count(self):
        model, proxy, _ = self.current()
        self.count.setText(
            f"{tr('showing')} {fa(proxy.rowCount())} {tr('of')} {fa(model.rowCount())}")

    def copy_rows(self, selected_only=False):
        """Copy as tab-separated text: pastes straight into Excel."""
        model, proxy, view = self.current()
        rows = []
        if selected_only:
            rows = sorted({i.row() for i in view.selectionModel().selectedRows()})
        whole = not rows
        if whole:
            rows = range(proxy.rowCount())
        lines = ["\t".join(h.strip("\u200f") for h in model.headers)] if whole else []
        for r in rows:
            values = [proxy.index(r, c).data() for c in range(proxy.columnCount())]
            values = ["" if v == "—" else v.strip("\u200f") for v in values]
            for c in (1, 4):  # row numbers are shown with localized digits
                values[c] = en(values[c])
            lines.append("\t".join(values))
        QGuiApplication.clipboard().setText("\n".join(lines))
        self.count.setText(f"{fa(len(rows))} {tr('copied')}")
        QTimer.singleShot(1800, self.update_count)

    def show_result(self, result, titles):
        self.result, self.titles = result, titles
        self.pairs = pair_rows(result)
        self.near = suggest(result, self.pairs)
        self.search.clear()
        self.render()
        self.show_filter("all")

    def render(self):
        """Fill both tables in the current language. Filter and sorting stay as they are."""
        self.heading.setText(f"{self.titles[0]}  ↔  {self.titles[1]}")
        counts = dict.fromkeys(FILTERS, 0)
        counts["near"] = len(self.near)
        rows, meta = [], []
        for p in self.pairs:
            tags = {"all", p.status} | ({"duplicate"} if p.duplicate else set())
            for tag in tags:
                counts[tag] += 1
            rows.append([p.value_a or "—", _rows(p.rows_a), tr(p.status),
                         p.value_b or "—", _rows(p.rows_b)])
            meta.append((p.status, tags))
        self.model.reset(rows, meta)
        self.near_model.reset(
            [[s.a.value_a, _rows(s.a.rows_a), tr(f"reason_{s.reason}"),
              s.b.value_b, _rows(s.b.rows_b)] for s in self.near],
            [("duplicate", {"all"})] * len(self.near))
        for name, button in self.buttons.items():
            label = tr("tab_near" if name == "near" else name)
            button.setText(f"{label}  {fa(counts[name])}")
        invalid = self.result.a.total("invalid") + self.result.b.total("invalid")
        self.note.setText(f"{fa(invalid)} {tr('invalid_warning')}" if invalid else "")
        self.update_count()
