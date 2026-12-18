"""Sheet preview: click a cell or header to pick the column, a row number to set the header."""
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QLabel, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)
from openpyxl.utils import get_column_letter

from excel.reader import preview
from gui import theme
from localization.manager import tr


class ColumnPicker(QFrame):
    def __init__(self, side: str):
        super().__init__()
        self.setObjectName("panel")
        self.side, self.path, self.column, self.header_row = side, None, 0, 1
        self.rows = []

        self.badge = QLabel(tr(f"side_{side}"))
        self.badge.setObjectName("heading")
        self.sheet = QComboBox()
        self.choice = QLabel()
        self.hint = QLabel(tr("pick_hint"))
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)

        top = QHBoxLayout()
        top.addWidget(self.badge)
        top.addWidget(self.sheet, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.choice)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.hint)

        self.sheet.currentTextChanged.connect(self.reload)
        self.table.cellClicked.connect(lambda _, c: self.pick(c))
        self.table.horizontalHeader().sectionClicked.connect(self.pick)
        self.table.verticalHeader().sectionClicked.connect(self.set_header)

    def load(self, path, sheets, column=0):
        self.path, self.column = path, column
        self.sheet.blockSignals(True)
        self.sheet.clear()
        self.sheet.addItems(sheets)
        self.sheet.blockSignals(False)
        self.reload()

    def reload(self):
        self.rows = preview(self.path, self.sheet.currentText())
        width = max((len(r) for r in self.rows), default=0)
        self.column = min(self.column, max(width - 1, 0))
        self.header_row = 1
        self.table.clear()
        self.table.setRowCount(len(self.rows))
        self.table.setColumnCount(width)
        self.table.setHorizontalHeaderLabels([get_column_letter(i + 1) for i in range(width)])
        for r, row in enumerate(self.rows):
            for c in range(width):
                value = row[c] if c < len(row) else None
                self.table.setItem(r, c, QTableWidgetItem("" if value is None else str(value)))
        self.paint()

    def state(self):
        return self.sheet.currentText(), self.column, self.header_row

    def restore(self, state):
        sheet, column, header = state
        index = self.sheet.findText(sheet)
        if index < 0:
            return
        self.sheet.blockSignals(True)
        self.sheet.setCurrentIndex(index)
        self.sheet.blockSignals(False)
        self.column = column
        self.reload()  # clamps the column to the sheet width
        if header <= len(self.rows):
            self.header_row = header
        self.paint()

    def retranslate(self):
        self.badge.setText(tr(f"side_{self.side}"))
        self.hint.setText(tr("pick_hint"))
        self.paint()

    def pick(self, column):
        self.column = column
        self.paint()

    def set_header(self, row):
        # Clicking the current header row again means "no header".
        self.header_row = 0 if self.header_row == row + 1 else row + 1
        self.paint()

    def paint(self):
        for r in range(self.table.rowCount()):
            for c in range(self.table.columnCount()):
                item = self.table.item(r, c)
                color = theme.colors["panel"]
                if r + 1 < self.header_row:
                    color = theme.colors["bg"]
                elif r + 1 == self.header_row:
                    color = theme.colors["hover"]
                elif c == self.column:
                    color = theme.colors[f"pick_{self.side}"]
                item.setBackground(QColor(color))
                font = item.font()
                font.setBold(r + 1 == self.header_row)
                item.setFont(font)
        self.choice.setText(f"{tr('selected_column')}: {self.title() or '-'}")

    def title(self):
        if not self.column_letter():
            return ""
        name = ""
        if self.header_row:
            row = self.rows[self.header_row - 1]
            if self.column < len(row) and row[self.column] is not None:
                name = str(row[self.column])
        return f"{name} ({self.column_letter()})" if name else self.column_letter()

    def column_letter(self):
        return get_column_letter(self.column + 1) if self.table.columnCount() else ""

    def selection(self):
        return self.sheet.currentText(), self.column_letter(), self.header_row + 1

