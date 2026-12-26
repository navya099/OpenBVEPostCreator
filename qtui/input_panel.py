"""입력 패널: 선형 파일, 구조물 엑셀(+측점 보정) — 선형과 구조물을 따로 받는다"""
import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QLabel, QMenu,
                               QPushButton, QVBoxLayout, QWidget)

from common.alignment import curve_rows, is_alignment, read_alignment
from common.file_io import try_read_file
from infrastructure.structuresystem import StructureProcessor
from project.project import STRUCTURES, Project
from project.structures import StructureSections


def alignment_summary(path: str) -> str:
    """선형 파일 요약 (줄 수, 측점 범위, 곡선·기울기 변화 수)"""
    if not path:
        return '선형 파일을 선택하세요.'
    if not os.path.exists(path):
        return f'⚠ 파일이 없습니다: {path}'
    try:
        if path.lower().endswith('.txt') and is_alignment(try_read_file(path)):
            rows = read_alignment(path)
            curves = sum(1 for a, b in zip(rows, rows[1:]) if a.radius == 0 and b.radius != 0)
            return (f'bve_alignment · {len(rows)}줄 · {rows[0].station:g} ~ {rows[-1].station:g}\n'
                    f'곡선 {curves}개 구간')
        rows = curve_rows(path)
        return f'예전 정보 파일 · {len(rows)}줄'
    except Exception as e:      # 형식 오류는 패널에 그대로 보여 준다
        return f'⚠ 읽을 수 없습니다: {e}'


def structure_summary(path: str, offset: float) -> str:
    if not path:
        return '구조물 엑셀을 선택하세요.'
    if not os.path.exists(path):
        return f'⚠ 파일이 없습니다: {path}'
    try:
        sp = StructureProcessor(path, station_offset=offset)
        sp.find_structure_section()
        bridges, tunnels = sp.structure_list['bridge'], sp.structure_list['tunnel']
        spans = [s.origin_sta for s, _ in bridges + tunnels] + [e.origin_sta for _, e in bridges + tunnels]
        text = f'교량 {len(bridges)}개 · 터널 {len(tunnels)}개'
        if spans:
            text += f'\n노선 측점 {min(spans):g} ~ {max(spans):g}'
        return text
    except Exception as e:
        return f'⚠ 읽을 수 없습니다: {e}'


def section_summary(inputs, target_directory: str = '') -> str:
    """구조물 단면 요약: 노선 파일의 구조물 구간 수·Object 폴더, 종류별 지정 CSV"""
    lines = []
    if inputs.route_path:
        if not os.path.exists(inputs.route_path):
            lines.append(f'⚠ 파일이 없습니다: {inputs.route_path}')
        else:
            try:
                sections = StructureSections(inputs.route_path, target_directory=target_directory, object_root=inputs.object_root)
                spans = sum(1 for _, _, value in sections.route.events if value is not None)
                lines.append(f'벽·노반 구간 {spans}개')
                lines.append(f'Object: {sections.object_root}' if sections.object_root
                             else '⚠ Object 폴더를 찾지 못했습니다 ("Object 폴더 지정…" 으로 고르세요)')
            except Exception as e:
                lines.append(f'⚠ 읽을 수 없습니다: {e}')
    for name in STRUCTURES:
        path = inputs.section_paths.get(name)
        if path:
            lines.append(f'{"" if os.path.exists(path) else "⚠ 파일 없음 — "}{name}: {os.path.basename(path)}')
    return '\n'.join(lines) or 'route.csv 를 고르면 횡단·3D 에 실제 구조물이 보이고, 표지판이 단면에 맞춰집니다.'


class InputPanel(QWidget):
    changed = Signal()            # 입력이 바뀜 (프로젝트 변경 표시)

    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project
        layout = QVBoxLayout(self)

        align = QGroupBox('선형')
        aform = QVBoxLayout(align)
        self.alignment_path = QLabel()
        self.alignment_path.setWordWrap(True)
        self.alignment_info = QLabel()
        self.alignment_info.setWordWrap(True)
        abtn = QPushButton('선형 파일 선택…')
        abtn.setToolTip('bveparser 가 만든 bve_alignment.txt (예전 curve_info/pitch_info, Civil3D xlsx 도 가능)')
        abtn.clicked.connect(self.choose_alignment)
        aform.addWidget(self.alignment_path)
        aform.addWidget(self.alignment_info)
        aform.addWidget(abtn)
        layout.addWidget(align)

        struct = QGroupBox('구조물')
        sform = QVBoxLayout(struct)
        self.structure_path = QLabel()
        self.structure_path.setWordWrap(True)
        self.structure_info = QLabel()
        self.structure_info.setWordWrap(True)
        sbtn = QPushButton('구조물 엑셀 선택…')
        sbtn.clicked.connect(self.choose_structure)
        offset_row = QFormLayout()
        self.station_offset = QDoubleSpinBox()
        self.station_offset.setRange(-10_000_000, 10_000_000)
        self.station_offset.setDecimals(3)
        self.station_offset.setToolTip('구조물 엑셀 측점 + 보정값 = 노선(선형 파일) 측점. 구간 측점 엑셀이면 Include 오프셋')
        self.station_offset.editingFinished.connect(self._offset_changed)
        offset_row.addRow('측점 보정', self.station_offset)
        sform.addWidget(self.structure_path)
        sform.addWidget(self.structure_info)
        sform.addLayout(offset_row)
        sform.addWidget(sbtn)
        layout.addWidget(struct)

        section = QGroupBox('구조물 단면 (보기·자동 맞춤)')
        cform = QVBoxLayout(section)
        self.route_path = QLabel()
        self.route_path.setWordWrap(True)
        self.section_info = QLabel()
        self.section_info.setWordWrap(True)
        rbtn = QPushButton('노선 파일 선택…')
        rbtn.setToolTip('BVE route.csv — $Include 를 따라가 측점마다 놓인 벽(.wall)·노반(.dike) 오브젝트를 찾는다')
        rbtn.clicked.connect(self.choose_route)
        self.object_button = QPushButton('Object 폴더 지정…')
        self.object_button.setToolTip('노선 파일이 BVE 폴더 밖에 있어 Object 폴더를 못 찾거나 다른 폴더를 찾을 때, Railway\\Object 폴더를 직접 고른다.\n'
                                      '고르기를 취소하면 지금 설정을 그대로 둔다.')
        self.object_button.clicked.connect(self.choose_object_root)
        self.section_button = QPushButton('종류별 단면 지정')
        self.section_button.setToolTip('노선 파일이 없거나 오브젝트를 못 찾을 때 쓸 구조물 오브젝트 CSV')
        menu = QMenu(self.section_button)
        for name in STRUCTURES:
            menu.addAction(f'{name} CSV 선택…', lambda checked=False, n=name: self.choose_section(n))
        menu.addSeparator()
        menu.addAction('단면 지정 모두 지우기', self.clear_sections)
        self.section_button.setMenu(menu)
        for w in (self.route_path, self.section_info, rbtn, self.object_button, self.section_button):
            cform.addWidget(w)
        layout.addWidget(section)
        layout.addStretch()
        self.refresh()

    def set_project(self, project: Project):
        self.project = project
        self.refresh()

    def refresh(self):
        inp = self.project.inputs
        self.alignment_path.setText(f'<b>{os.path.basename(inp.alignment_path) or "(없음)"}</b>')
        self.alignment_path.setToolTip(inp.alignment_path)
        self.alignment_info.setText(alignment_summary(inp.alignment_path))
        self.structure_path.setText(f'<b>{os.path.basename(inp.structure_excel_path) or "(없음)"}</b>')
        self.structure_path.setToolTip(inp.structure_excel_path)
        self.station_offset.blockSignals(True)
        self.station_offset.setValue(inp.structure_station_offset)
        self.station_offset.blockSignals(False)
        self.structure_info.setText(structure_summary(inp.structure_excel_path, inp.structure_station_offset))
        self.route_path.setText(f'<b>{os.path.basename(inp.route_path) or "(없음)"}</b>')
        self.route_path.setToolTip(inp.route_path)
        self.section_info.setText(section_summary(inp, self.project.settings.target_directory))

    def _start_dir(self, path):
        return os.path.dirname(path) if path else (os.path.dirname(self.project.path) if self.project.path else '')

    def choose_alignment(self):
        path, _ = QFileDialog.getOpenFileName(self, '선형 파일(bve_alignment.txt) 선택',
                                              self._start_dir(self.project.inputs.alignment_path),
                                              '선형 파일 (*.txt *.xlsx);;모든 파일 (*)')
        if path:
            self.project.inputs.alignment_path = path
            self.refresh()
            self.changed.emit()

    def choose_structure(self):
        path, _ = QFileDialog.getOpenFileName(self, '구조물 엑셀 선택',
                                              self._start_dir(self.project.inputs.structure_excel_path),
                                              '엑셀 (*.xlsx);;모든 파일 (*)')
        if path:
            self.project.inputs.structure_excel_path = path
            self.refresh()
            self.changed.emit()

    def choose_route(self):
        path, _ = QFileDialog.getOpenFileName(self, 'BVE 노선 파일(route.csv) 선택',
                                              self._start_dir(self.project.inputs.route_path),
                                              'BVE 노선 (*.csv);;모든 파일 (*)')
        if path:
            self.project.inputs.route_path = path
            self.refresh()
            self.changed.emit()

    def choose_object_root(self):
        inp = self.project.inputs
        path = QFileDialog.getExistingDirectory(self, 'BVE Object 폴더 선택', inp.object_root or self._start_dir(inp.route_path))
        if path:
            inp.object_root = path
            self.refresh()
            self.changed.emit()

    def choose_section(self, structure: str):
        path, _ = QFileDialog.getOpenFileName(self, f'{structure} 단면 오브젝트 CSV 선택',
                                              self._start_dir(self.project.inputs.section_paths.get(structure, '')),
                                              'BVE 오브젝트 (*.csv);;모든 파일 (*)')
        if path:
            self.project.inputs.section_paths[structure] = path
            self.refresh()
            self.changed.emit()

    def clear_sections(self):
        if self.project.inputs.section_paths:
            self.project.inputs.section_paths = {}
            self.refresh()
            self.changed.emit()

    def _offset_changed(self):
        value = self.station_offset.value()
        if value != self.project.inputs.structure_station_offset:
            self.project.inputs.structure_station_offset = value
            self.refresh()
            self.changed.emit()
