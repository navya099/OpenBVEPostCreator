"""표지판 테이블 모델 — Project.signs 를 그대로 보여 주고, 편집은 Project.update_sign 으로 한다"""
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QBrush, QColor

from project.project import POINTS, STRUCTURES, Project

SOURCE_TEXT = {'auto': '자동', 'edited': '수정', 'manual': '수동'}
SOURCE_COLOR = {'edited': QColor('#fff4d6'), 'manual': QColor('#e3f2ff')}


class Column:
    KIND, STATION, LABEL, POINT, NO, STRUCTURE, X, Y, SOURCE = range(9)
    HEADERS = ['종류', '측점', '표지 측점', '주요점', '번호', '구조물', 'x', 'y', '출처']
    EDITABLE = {STATION, LABEL, POINT, NO, STRUCTURE, X, Y}
    ATTRS = {STATION: 'station', LABEL: 'label_station', POINT: 'point', NO: 'no',
             STRUCTURE: 'structure', X: 'x', Y: 'y'}


def _fmt(value: float) -> str:
    return f'{value:.3f}'.rstrip('0').rstrip('.')


class SignTableModel(QAbstractTableModel):
    edited = Signal()          # 표지판이 바뀌면 (프로젝트 변경 표시용)
    error = Signal(str)        # 잘못된 입력

    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project
        self.refit = lambda: None      # 구조물 단면 자동 맞춤 (MainWindow 가 끼운다) — 목록·속성이 바뀔 때마다

    def set_project(self, project: Project):
        self.beginResetModel()
        self.project = project
        self.endResetModel()

    def refresh(self):
        """프로젝트 표지판 목록이 통째로 바뀐 뒤 (생성·추가·삭제)"""
        self.refit()
        self.beginResetModel()
        self.endResetModel()

    def refresh_offsets(self):
        """입력·설정이 바뀐 뒤 x·y 만 다시 (선택 유지)"""
        self.refit()
        if self.project.signs:
            self.dataChanged.emit(self.index(0, Column.X), self.index(self.rowCount() - 1, Column.Y))

    def sign_at(self, row: int):
        return self.project.signs[row]

    def row_of(self, sign_id: str) -> int:
        return next((i for i, s in enumerate(self.project.signs) if s.id == sign_id), -1)

    # ── Qt 모델 ──────────────────────────────────────────────────
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.project.signs)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(Column.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return Column.HEADERS[section]
        return None

    def flags(self, index):
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if index.column() in Column.EDITABLE:
            f |= Qt.ItemIsEditable
        return f

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        sign = self.project.signs[index.row()]
        col = index.column()
        if role == Qt.UserRole:          # 정렬용 원래 값
            return self._sort_value(sign, col)
        if role == Qt.BackgroundRole:
            color = SOURCE_COLOR.get(sign.source)
            return QBrush(color) if color else None
        if role == Qt.ForegroundRole and col in (Column.X, Column.Y):
            note, failed = self._fit_state(sign, col)
            if failed:
                return QBrush(QColor('#c62828'))
            if (sign.x if col == Column.X else sign.y) is None:
                return QBrush(QColor('#00796b' if note else '#9a9a9a'))      # 단면에 자동 맞춤 / 구조물 기본 오프셋
        if role == Qt.ToolTipRole and col in (Column.X, Column.Y):
            if note := self._fit_state(sign, col)[0]:
                return note
            return '비우면 자동 (터널·교량 x 는 단면의 벽·난간 턱, 그 밖은 구조물별 기본 오프셋)'
        if role == Qt.TextAlignmentRole and col in (Column.STATION, Column.LABEL, Column.NO, Column.X, Column.Y):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.EditRole:
            return self._edit_value(sign, col)
        if role == Qt.DisplayRole:
            return self._display(sign, col)
        return None

    @staticmethod
    def _fit_state(sign, col):
        """그 칸에 보일 자동 맞춤 (설명, ⚠ 인지): 터널·교량은 x(벽·난간 턱), 토공은 y(기둥 길이 — y 값은 그대로).
        옆 선로를 피한 결과는 x"""
        states = [(sign.fit_note, sign.fit_failed or sign.fit_far)] if col == (Column.Y if sign.structure == '토공' else Column.X) else []
        if col == Column.X:
            states.append((sign.rail_note, sign.rail_failed))
        return '\n'.join(n for n, _ in states if n), any(f for _, f in states)

    def _offset(self, sign):
        defaults = self.project.settings.offset or {k: (0.0, 0.0) for k in STRUCTURES}
        return sign.offset(defaults)

    def _display(self, sign, col):
        if col == Column.KIND:
            return sign.kind
        if col == Column.STATION:
            return _fmt(sign.station)
        if col == Column.LABEL:
            return _fmt(sign.label_station)
        if col == Column.POINT:
            return sign.point
        if col == Column.NO:
            return '' if sign.kind == '거리표' else str(sign.no)
        if col == Column.STRUCTURE:
            return sign.structure
        if col in (Column.X, Column.Y):
            text = _fmt(self._offset(sign)[col - Column.X])
            return f'⚠ {text}' if self._fit_state(sign, col)[1] else text
        if col == Column.SOURCE:
            return SOURCE_TEXT.get(sign.source, sign.source)

    def _edit_value(self, sign, col):
        if col in (Column.X, Column.Y):
            value = sign.x if col == Column.X else sign.y
            return '' if value is None else _fmt(value)
        return self._display(sign, col)

    def _sort_value(self, sign, col):
        if col in (Column.STATION, Column.LABEL, Column.NO):
            return getattr(sign, Column.ATTRS[col])
        if col in (Column.X, Column.Y):
            return self._offset(sign)[col - Column.X]
        return self._display(sign, col)

    def options(self, index) -> list[str] | None:
        """콤보로 고르는 칸의 선택지"""
        sign = self.project.signs[index.row()]
        if index.column() == Column.POINT:
            return list(POINTS[sign.kind])
        if index.column() == Column.STRUCTURE:
            return list(STRUCTURES)
        return None

    def setData(self, index, value, role=Qt.EditRole):
        if role != Qt.EditRole or not index.isValid() or index.column() not in Column.EDITABLE:
            return False
        sign = self.project.signs[index.row()]
        col = index.column()
        try:
            parsed = self._parse(col, value)
        except ValueError:
            self.error.emit(f'{Column.HEADERS[col]}: 숫자를 입력하세요 ({value})')
            return False
        if parsed == getattr(sign, Column.ATTRS[col]):
            return False
        try:
            self.project.update_sign(sign.id, **{Column.ATTRS[col]: parsed})
        except (ValueError, AttributeError) as e:
            self.error.emit(str(e))
            return False
        self.refit()
        row = index.row()
        self.dataChanged.emit(self.index(row, 0), self.index(row, self.columnCount() - 1))
        self.edited.emit()
        return True

    @staticmethod
    def _parse(col, value):
        text = str(value).strip()
        if col in (Column.X, Column.Y):
            return None if text == '' else float(text)
        if col in (Column.STATION, Column.LABEL):
            return float(text)
        if col == Column.NO:
            return int(float(text)) if text else 0
        return text


class SignFilterProxy(QSortFilterProxyModel):
    """종류·출처·측점 범위 필터 + 숫자 정렬"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.kinds: set[str] | None = None
        self.text = ''
        self.setSortRole(Qt.UserRole)

    def set_kinds(self, kinds):
        self.kinds = set(kinds) if kinds is not None else None
        self.invalidateFilter()

    def set_text(self, text: str):
        self.text = text.strip()
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        sign = self.sourceModel().sign_at(row)
        if self.kinds is not None and sign.kind not in self.kinds:
            return False
        if self.text:
            hay = ' '.join(str(v) for v in (sign.kind, sign.point, sign.structure, sign.no, sign.station,
                                             sign.label_station, SOURCE_TEXT.get(sign.source, '')))
            return all(word in hay for word in self.text.split())
        return True
