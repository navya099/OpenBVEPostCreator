"""표지판 테이블: 종류 필터·검색 + 칸 편집(콤보/숫자)"""
from PySide6.QtCore import QItemSelectionModel, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QStyledItemDelegate, QTableView, QVBoxLayout, QWidget)

from model.sign import KINDS
from qtui.sign_model import SignFilterProxy, SignTableModel


class OptionDelegate(QStyledItemDelegate):
    """주요점·구조물은 콤보, 나머지는 기본 편집기"""

    def _options(self, index):
        proxy = index.model()
        return proxy.sourceModel().options(proxy.mapToSource(index))

    def createEditor(self, parent, option, index):
        options = self._options(index)
        if options:
            combo = QComboBox(parent)
            combo.addItems(options)
            return combo
        return super().createEditor(parent, option, index)

    def setEditorData(self, editor, index):
        if isinstance(editor, QComboBox):
            editor.setCurrentText(index.data(Qt.EditRole))
            return
        super().setEditorData(editor, index)

    def setModelData(self, editor, model, index):
        if isinstance(editor, QComboBox):
            model.setData(index, editor.currentText(), Qt.EditRole)
            return
        super().setModelData(editor, model, index)


class SignTable(QWidget):
    selection_changed = Signal(list)       # 선택한 표지판 id 목록

    def __init__(self, model: SignTableModel, parent=None):
        super().__init__(parent)
        self.model = model
        self.proxy = SignFilterProxy(self)
        self.proxy.setSourceModel(model)

        bar = QHBoxLayout()
        bar.addWidget(QLabel('종류:'))
        self.kind_checks = {}
        for kind in KINDS:
            check = QCheckBox(kind)
            check.setChecked(True)
            check.toggled.connect(self._apply_kinds)
            bar.addWidget(check)
            self.kind_checks[kind] = check
        bar.addSpacing(12)
        self.search = QLineEdit()
        self.search.setPlaceholderText('검색 (주요점, 구조물, 측점, 출처 …)')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.proxy.set_text)
        bar.addWidget(self.search, 1)
        self.count_label = QLabel()
        bar.addWidget(self.count_label)

        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setItemDelegate(OptionDelegate(self.view))
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(1, Qt.AscendingOrder)
        self.view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.view.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
                                  | QAbstractItemView.AnyKeyPressed)
        self.view.verticalHeader().setDefaultSectionSize(22)
        self.view.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.view.horizontalHeader().setStretchLastSection(True)
        for col, width in enumerate((70, 95, 95, 60, 50, 60, 70, 70, 60)):
            self.view.setColumnWidth(col, width)
        self.view.setAlternatingRowColors(False)
        self.view.selectionModel().selectionChanged.connect(self._emit_selection)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self.view)

        for signal in (model.modelReset, model.dataChanged, self.proxy.layoutChanged,
                       self.proxy.rowsInserted, self.proxy.rowsRemoved, self.proxy.modelReset):
            signal.connect(self._update_count)
        self._update_count()

    def _apply_kinds(self):
        self.proxy.set_kinds([k for k, c in self.kind_checks.items() if c.isChecked()])
        self._update_count()

    def _update_count(self, *args):
        self.count_label.setText(f'{self.proxy.rowCount()} / {self.model.rowCount()}개')

    def set_context_actions(self, actions):
        """오른쪽 클릭 메뉴 (추가·삭제 등)"""
        self.view.setContextMenuPolicy(Qt.ActionsContextMenu)
        for action in actions:
            self.view.addAction(action)

    def set_editable(self, editable: bool):
        self.view.setEditTriggers(
            (QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed | QAbstractItemView.AnyKeyPressed)
            if editable else QAbstractItemView.NoEditTriggers)

    def selected_ids(self) -> list[str]:
        rows = {self.proxy.mapToSource(i).row() for i in self.view.selectionModel().selectedRows()}
        return [self.model.sign_at(r).id for r in sorted(rows)]

    def select_ids(self, ids):
        sel = self.view.selectionModel()
        sel.clearSelection()
        for sid in ids:
            row = self.model.row_of(sid)
            if row < 0:
                continue
            index = self.proxy.mapFromSource(self.model.index(row, 0))
            if index.isValid():
                sel.select(index, QItemSelectionModel.Select | QItemSelectionModel.Rows)
                self.view.scrollTo(index)

    def _emit_selection(self, *args):
        self.selection_changed.emit(self.selected_ids())
