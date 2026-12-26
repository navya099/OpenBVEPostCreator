"""설정·생성·표지판 추가 대화상자"""
import copy

from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QRadioButton, QSpinBox, QVBoxLayout, QWidget)

from config import ALIGNMENT_TYPES
from model.sign import KINDS
from project.project import DEFAULT_OFFSET, POINTS, STRUCTURES, ProjectSettings

STATION_MAX = 10_000_000.0


def station_box(value=0.0, decimals=3) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(-STATION_MAX, STATION_MAX)
    box.setDecimals(decimals)
    box.setValue(value)
    box.setGroupSeparatorShown(False)
    return box


def offset_box(value=0.0) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(-100.0, 100.0)
    box.setDecimals(3)
    box.setSingleStep(0.1)
    box.setValue(value)
    return box


class SettingsDialog(QDialog):
    """프로젝트 설정: 노선 종류, 오프셋, 선로, 파정·역방향, 대상 폴더, .freeobj 시작 번호"""

    def __init__(self, settings: ProjectSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle('프로젝트 설정')
        self.settings = copy.deepcopy(settings)
        s = self.settings
        layout = QVBoxLayout(self)

        # 노선·대상
        general = QGroupBox('일반')
        form = QFormLayout(general)
        self.alignment_type = QComboBox()
        self.alignment_type.addItems(ALIGNMENT_TYPES)
        if s.alignment_type:
            self.alignment_type.setCurrentText(s.alignment_type)
        form.addRow('노선 종류', self.alignment_type)
        target_row = QHBoxLayout()
        self.target = QLineEdit(s.target_directory)
        self.target.setPlaceholderText('BVE 루트의 Object 폴더 아래 (예: .../Railway/Object/노선/post)')
        browse = QPushButton('찾기…')
        browse.clicked.connect(self._browse_target)
        target_row.addWidget(self.target, 1)
        target_row.addWidget(browse)
        form.addRow('대상 폴더', target_row)
        layout.addWidget(general)

        # 오프셋
        offset_group = QGroupBox('구조물별 기본 오프셋 (선로 기준 x, y)')
        grid = QGridLayout(offset_group)
        grid.addWidget(QLabel('x'), 0, 1)
        grid.addWidget(QLabel('y'), 0, 2)
        offset = s.offset or DEFAULT_OFFSET
        self.offset_boxes = {}
        for row, name in enumerate(STRUCTURES, 1):
            grid.addWidget(QLabel(name), row, 0)
            x, y = offset_box(offset[name][0]), offset_box(offset[name][1])
            grid.addWidget(x, row, 1)
            grid.addWidget(y, row, 2)
            self.offset_boxes[name] = (x, y)
        note = QLabel('y 는 템플릿 원점에서 더 올리는 값. 터널 템플릿은 참고도 설치 높이(레일면 → 판 아래 끝: '
                      '거리표·기울기표 2.0m, 곡선표·종곡선표 1.5m)가 이미 들어 있어 0 이면 표준 높이다.')
        note.setWordWrap(True)
        note.setStyleSheet('color: #666')
        grid.addWidget(note, len(STRUCTURES) + 1, 0, 1, 3)
        self.tunnel_fit = QCheckBox('터널 표지판 x 를 구조물 단면의 벽에 자동으로 맞춤')
        self.tunnel_fit.setToolTip('입력 패널에서 노선 파일이나 터널 단면을 골랐을 때만. 표에서 x 를 직접 넣은 표지판은 그대로 둔다.\n'
                                   '확폭 구간은 옆 선로에 놓인 터널의 벽에 붙이고, 선로에서 8m 넘게 멀어지면 표에 ⚠ 로 보인다.\n'
                                   '벽을 찾지 못한 표지판은 위의 기본 오프셋을 쓰고 표에 ⚠ 로 보인다.')
        self.tunnel_fit.setChecked(s.tunnel_fit)
        grid.addWidget(self.tunnel_fit, len(STRUCTURES) + 2, 0, 1, 3)
        self.pole_fit = QCheckBox('토공 표지판 기둥을 구조물 단면의 바닥(승강장이면 승강장 바닥)까지 맞춤 (판 높이는 그대로)')
        self.pole_fit.setToolTip('입력 패널에서 노선 파일이나 토공 단면을 골랐을 때만. 바닥을 찾지 못한 표지판은 기둥을 그대로 두고 표에 ⚠ 로 보인다.')
        self.pole_fit.setChecked(s.pole_fit)
        grid.addWidget(self.pole_fit, len(STRUCTURES) + 3, 0, 1, 3)
        self.bridge_fit = QCheckBox('교량 표지판을 구조물 단면의 난간 턱 안쪽 판(배수구 판)에 자동으로 맞춤')
        self.bridge_fit.setToolTip('입력 패널에서 노선 파일이나 교량 단면을 골랐을 때만. 턱 안쪽에 붙은 판이 없으면 턱 위에 세운다. x 를 직접 넣은 표지판은 기둥 길이만 맞춘다.')
        self.bridge_fit.setChecked(s.bridge_fit)
        grid.addWidget(self.bridge_fit, len(STRUCTURES) + 4, 0, 1, 3)
        self.rail_fit = QCheckBox('대피선 등 옆 선로에 너무 가까운 토공 표지판을 옮김')
        self.rail_fit.setToolTip('입력 패널에서 노선 파일을 골랐을 때만. 옆 선로 중심에서 2.1m 안이면 선로 사이 가운데로, 사이가 4.2m 보다 좁으면 옆 선로 바깥쪽으로 옮긴다.\n'
                                 '옮길 자리가 없거나 x 를 직접 넣었으면 그대로 두고 표의 x 에 ⚠ 로 보인다. 전주와 겹치는지는 확인하지 않는다.')
        self.rail_fit.setChecked(s.rail_fit)
        grid.addWidget(self.rail_fit, len(STRUCTURES) + 5, 0, 1, 3)
        layout.addWidget(offset_group)

        # 선로
        track = QGroupBox('선로')
        tform = QFormLayout(track)
        self.mode_single = QRadioButton('단선')
        self.mode_double = QRadioButton('복선')
        mode_group = QButtonGroup(self)
        for b in (self.mode_single, self.mode_double):
            mode_group.addButton(b)
        (self.mode_double if s.track_mode == 'double' else self.mode_single).setChecked(True)
        mode_row = QHBoxLayout()
        mode_row.addWidget(self.mode_single)
        mode_row.addWidget(self.mode_double)
        mode_row.addStretch()
        tform.addRow('방식', mode_row)
        self.main_side = QComboBox()
        self.main_side.addItems(['좌측', '우측'])
        self.main_side.setCurrentIndex(0 if (s.track_direction or {}).get('main', -1) == -1 else 1)
        tform.addRow('본선(하선) 설치 방향', self.main_side)
        self.main_index = QSpinBox()
        self.main_index.setRange(0, 999)
        self.main_index.setValue((s.track_index or {}).get('main') or 0)
        tform.addRow('본선 선로 번호', self.main_index)
        self.sub_index = QSpinBox()
        self.sub_index.setRange(0, 999)
        self.sub_index.setValue((s.track_index or {}).get('sub') or 1)
        tform.addRow('상선 선로 번호 (복선)', self.sub_index)
        self.track_distance = offset_box(s.track_distance or 4.3)
        self.track_distance.setToolTip('노선 파일에 상선 레일의 위치(.rail)가 있으면 측점마다 그 값을 쓰고, 없는 구간에만 이 값을 쓴다.')
        tform.addRow('선로 중심 간격 (복선, 노선 파일에 없을 때)', self.track_distance)
        layout.addWidget(track)

        # 측점 (파정·역방향)
        station = QGroupBox('표지 측점')
        sform = QFormLayout(station)
        self.use_bc = QCheckBox('파정 사용 (운영측점 = 설계측점 + 파정 값)')
        self.use_bc.setChecked(s.isbrokenchain)
        self.bc = station_box(s.brokenchain)
        sform.addRow(self.use_bc)
        sform.addRow('파정 값', self.bc)
        self.reverse = QCheckBox('역방향 (운영 방향이 설계와 반대)')
        self.reverse.setChecked(s.is_reverse)
        sform.addRow(self.reverse)
        self.reverse_start = station_box(s.reverse_start)
        sform.addRow('역방향 시작 측점', self.reverse_start)
        self.use_reverse_end = QCheckBox('설계 끝 측점 직접 지정 (끄면 선형 파일 마지막 측점)')
        self.use_reverse_end.setChecked(s.reverse_end is not None)
        self.reverse_end = station_box(s.reverse_end or 0.0)
        sform.addRow(self.use_reverse_end)
        sform.addRow('설계 끝 측점', self.reverse_end)
        layout.addWidget(station)
        for w in (self.use_bc, self.reverse, self.use_reverse_end):
            w.toggled.connect(self._update_enabled)

        # 번호
        index_group = QGroupBox('.freeobj 시작 번호')
        iform = QHBoxLayout(index_group)
        self.start_index = {}
        for kind in KINDS:
            box = QSpinBox()
            box.setRange(0, 99999)
            box.setValue(s.start_index.get(kind, 0))
            iform.addWidget(QLabel(kind))
            iform.addWidget(box)
            self.start_index[kind] = box
        layout.addWidget(index_group)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update_enabled()

    def _browse_target(self):
        path = QFileDialog.getExistingDirectory(self, '대상 폴더', self.target.text())
        if path:
            self.target.setText(path)

    def _update_enabled(self):
        reverse = self.reverse.isChecked()
        self.use_bc.setEnabled(not reverse)      # 역방향은 파정을 쓰지 않는다
        self.bc.setEnabled(self.use_bc.isChecked() and not reverse)
        self.reverse_start.setEnabled(reverse)
        self.use_reverse_end.setEnabled(reverse)
        self.reverse_end.setEnabled(reverse and self.use_reverse_end.isChecked())

    def result_settings(self) -> ProjectSettings:
        s = self.settings
        s.alignment_type = self.alignment_type.currentText()
        s.target_directory = self.target.text().strip()
        s.offset = {k: (x.value(), y.value()) for k, (x, y) in self.offset_boxes.items()}
        s.bridge_fit = self.bridge_fit.isChecked()
        s.rail_fit = self.rail_fit.isChecked()
        s.pole_fit = self.pole_fit.isChecked()
        s.tunnel_fit = self.tunnel_fit.isChecked()
        double = self.mode_double.isChecked()
        s.track_mode = 'double' if double else 'single'
        main = -1 if self.main_side.currentIndex() == 0 else 1
        s.track_direction = {'main': main, 'sub': -main if double else None}
        s.track_index = {'main': self.main_index.value(), 'sub': self.sub_index.value() if double else None}
        s.track_distance = self.track_distance.value()
        s.is_reverse = self.reverse.isChecked()
        s.isbrokenchain = self.use_bc.isChecked() and not s.is_reverse
        s.brokenchain = self.bc.value()
        s.reverse_start = self.reverse_start.value()
        s.reverse_end = self.reverse_end.value() if (s.is_reverse and self.use_reverse_end.isChecked()) else None
        s.start_index = {k: b.value() for k, b in self.start_index.items()}
        return s


class GenerateDialog(QDialog):
    """생성: 종류 선택 + 전체/구간"""

    def __init__(self, full_range: tuple[float, float] | None, parent=None, kinds=KINDS, last=None):
        super().__init__(parent)
        self.setWindowTitle('표지판 생성')
        layout = QVBoxLayout(self)

        kind_group = QGroupBox('종류')
        krow = QHBoxLayout(kind_group)
        self.kind_checks = {}
        for kind in KINDS:
            check = QCheckBox(kind)
            check.setChecked(kind in kinds)
            krow.addWidget(check)
            self.kind_checks[kind] = check
        layout.addWidget(kind_group)

        range_group = QGroupBox('범위')
        rform = QFormLayout(range_group)
        self.whole = QRadioButton('전체' + (f'  ({full_range[0]:g} ~ {full_range[1]:g})' if full_range else ''))
        self.section = QRadioButton('구간 [시작, 끝)')
        group = QButtonGroup(self)
        group.addButton(self.whole)
        group.addButton(self.section)
        rform.addRow(self.whole)
        rform.addRow(self.section)
        start, end = last or full_range or (0.0, 0.0)
        self.start = station_box(start)
        self.end = station_box(end)
        rform.addRow('시작 측점', self.start)
        rform.addRow('끝 측점', self.end)
        if full_range is None:
            self.whole.setEnabled(False)
            self.section.setChecked(True)
        else:
            (self.section if last else self.whole).setChecked(True)
        self.whole.toggled.connect(self._update)
        layout.addWidget(range_group)
        layout.addWidget(QLabel('측점은 설계측점(선형 파일과 같은 측점)입니다.'))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText('생성')
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update()

    def _update(self):
        section = self.section.isChecked()
        self.start.setEnabled(section)
        self.end.setEnabled(section)

    def _accept(self):
        if not self.kinds():
            QMessageBox.warning(self, '표지판 생성', '종류를 하나 이상 고르세요.')
            return
        if self.section.isChecked() and self.end.value() <= self.start.value():
            QMessageBox.warning(self, '표지판 생성', '끝 측점은 시작 측점보다 커야 합니다.')
            return
        self.accept()

    def kinds(self) -> list[str]:
        return [k for k, c in self.kind_checks.items() if c.isChecked()]

    def station_range(self):
        """(start, end) — 전체면 (None, None)"""
        if self.whole.isChecked():
            return None, None
        return self.start.value(), self.end.value()


KEEP, OVERWRITE, CANCEL = 'keep', 'overwrite', 'cancel'


def ask_user_signs(parent: QWidget, kind: str, count: int) -> str:
    """다시 생성할 구간에 수정·수동 표지판이 있을 때"""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle('다시 생성')
    box.setText(f'{kind}: 생성 범위에 수정했거나 직접 추가한 표지판이 {count}개 있습니다.')
    box.setInformativeText('보존하면 같은 자리의 새 자동 표지판 대신 수정본을 남깁니다.')
    keep = box.addButton('보존', QMessageBox.AcceptRole)
    overwrite = box.addButton('덮어쓰기', QMessageBox.DestructiveRole)
    box.addButton('취소', QMessageBox.RejectRole)
    box.setDefaultButton(keep)
    box.exec()
    clicked = box.clickedButton()
    return KEEP if clicked is keep else OVERWRITE if clicked is overwrite else CANCEL


AUTO = '자동'


class AddSignDialog(QDialog):
    """임의 위치 표지판 추가: 종류·측점을 고르면 나머지(IP/VIP, 주요점, 구조물, 표지 측점)는 노선에서 채운다.
    채운 값은 아래 미리보기로 보여 주고, 주요점·번호·구조물·x·y 는 직접 정할 수도 있다."""

    def __init__(self, factory, station: float = 0.0, kind: str = KINDS[0], parent=None):
        super().__init__(parent)
        self.setWindowTitle('표지판 추가')
        self.factory = factory
        self.sign = None
        form = QFormLayout()
        self.kind = QComboBox()
        self.kind.addItems(KINDS)
        self.kind.setCurrentText(kind)
        form.addRow('종류', self.kind)
        self.station = station_box(station)
        form.addRow('측점 (설계)', self.station)
        self.point = QComboBox()
        form.addRow('주요점', self.point)
        self.no = QSpinBox()
        self.no.setRange(0, 99999)
        self.no.setSpecialValueText(AUTO)
        self.no_label = QLabel('IP 번호')
        form.addRow(self.no_label, self.no)
        self.structure = QComboBox()
        self.structure.addItems((AUTO,) + STRUCTURES)
        form.addRow('구조물', self.structure)
        self.x = QLineEdit()
        self.y = QLineEdit()
        for box in (self.x, self.y):
            box.setPlaceholderText('비우면 자동')
        form.addRow('x', self.x)
        form.addRow('y', self.y)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.preview.setMinimumWidth(320)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.preview)
        layout.addWidget(self.buttons)

        self._kind_changed()
        self.kind.currentTextChanged.connect(self._kind_changed)
        for signal in (self.station.valueChanged, self.point.currentTextChanged, self.no.valueChanged,
                       self.structure.currentTextChanged, self.x.textChanged, self.y.textChanged):
            signal.connect(self._update)

    def _kind_changed(self):
        kind = self.kind.currentText()
        self.point.blockSignals(True)
        self.point.clear()
        self.point.addItems((AUTO,) + POINTS[kind])
        self.point.blockSignals(False)
        self.no.setVisible(kind != '거리표')
        self.no_label.setVisible(kind != '거리표')
        self.no_label.setText('IP 번호' if kind == '곡선표' else 'VIP 번호')
        self._update()

    @staticmethod
    def _number(box: QLineEdit):
        text = box.text().strip()
        return float(text) if text else None

    def _update(self):
        self.sign = None
        try:
            point, structure = self.point.currentText(), self.structure.currentText()
            sign = self.factory.make(self.kind.currentText(), self.station.value(),
                                     point=None if point == AUTO else point, no=self.no.value() or None,
                                     structure=None if structure == AUTO else structure,
                                     x=self._number(self.x), y=self._number(self.y))
        except Exception as e:
            self.preview.setText(f'⚠ {e}')
            self.preview.setStyleSheet('color: #c62828')
        else:
            self.sign = sign
            self.preview.setText(describe_sign(sign))
            self.preview.setStyleSheet('')
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(self.sign is not None)


def describe_sign(sign) -> str:
    """미리보기 한 줄: 종류 번호 주요점 · 표지 측점 · 구조물 (곡선·기울기 제원)"""
    head = sign.kind if sign.kind == '거리표' else f'{sign.kind} {"IP" if sign.kind == "곡선표" else "VIP"}{sign.no}'
    text = f'{head} {sign.point} · 표지 측점 {sign.label_station:g} · {sign.structure}'
    p = sign.params
    if 'ip' in p:
        text += f' · R={p["ip"].radius:g} · {p["speed"]}km/h'
    if 'vip' in p:
        text += f' · {p["prev_slope"] * 1000:g}‰ → {p["next_slope"] * 1000:g}‰'
    if sign.design_point != sign.point:
        text += f' (템플릿 {sign.design_point})'
    return text
