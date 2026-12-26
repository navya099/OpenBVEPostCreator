"""뷰포트: 평면 · 종단 · 횡단 · 3D — 선로와 표지판 배치를 테이블과 함께 본다

- 평면/종단: 전체 선로와 구조물, 표지판 점. 점을 누르면 테이블에서 그 표지판을 고른다.
- 횡단: 고른 표지판 자리에서 진행 방향으로 본 모습 (선로·레일과 템플릿 메시를 선로 좌표로).
- 3D: 고른 표지판 주변 (±RANGE_3D m) 선로와 표지판 메시. OpenGL 이 없으면 안내만 보인다.
테이블을 고치면 바로 다시 그린다 (MainWindow 가 update_signs 를 부른다).
"""
import math
import os

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QMenu, QTabWidget, QVBoxLayout, QWidget

from infrastructure.csvmesh import template_mesh
from project.fitting import SIDING_WALL, TRACK_CLEARANCE, fit_distance, plate_profile
from project.geometry import TrackGeometry, structure_spans
from project.project import Project
from project.structures import BLOCK, StructureSections, floor_height, track_sides, wall_distance

KIND_COLOR = {'거리표': '#2e7d32', '곡선표': '#1565c0', '기울기표': '#c62828'}
SOURCE_SYMBOL = {'auto': 'o', 'edited': 'd', 'manual': 's'}
STRUCT_COLOR = {'교량': (30, 136, 229), '터널': (97, 97, 97)}
SELECT_PEN = pg.mkPen('#ff9800', width=3)
GAUGE = 1.435
SIDING_VIEW = 20.0         # 횡단: 이 안의 대피선은 화면에 다 들어오게 한다
RANGE_3D = 150.0
RANGE_STRUCTURE_3D = 50.0      # 구조물 메시는 무거워서 표지판 앞뒤만
SECTION_MARGIN = 2.5           # 횡단: 표지판 바깥으로 보여 주는 폭

pg.setConfigOptions(antialias=True, background='w', foreground='#333')


class ViewData:
    """뷰포트가 같이 쓰는 선형·구조물 (입력이 바뀌면 다시 읽는다)"""

    def __init__(self):
        self.key = None
        self.geometry: TrackGeometry | None = None
        self.spans = {'교량': [], '터널': []}
        self.sections = StructureSections()
        self.message = ''

    def load(self, project: Project):
        inp = self.project_key(project)
        if inp == self.key:
            return
        self.key = inp
        self.geometry, self.spans, self.message = None, {'교량': [], '터널': []}, ''
        try:
            self.geometry = TrackGeometry.from_path(project.inputs.alignment_path)
            if self.geometry is None:
                self.message = ('선형 파일(bve_alignment.txt)을 선택하면 선로가 보입니다.'
                                if not project.inputs.alignment_path else
                                '이 선형 파일에는 좌표가 없습니다 (bve_alignment.txt 필요).')
        except Exception as e:
            self.message = f'선형 파일을 읽지 못했습니다: {e}'
        try:
            self.spans = structure_spans(project.inputs.structure_excel_path,
                                         project.inputs.structure_station_offset)
        except Exception:
            self.spans = {'교량': [], '터널': []}

        self.sections = StructureSections.from_project(project)

    def placements(self, sign, settings):
        """표지판의 실제 설치. 상선 위치는 그 측점의 노선 파일 값"""
        return self.geometry.placements(sign, settings, self.sections.sub_center(sign.station))

    @staticmethod
    def project_key(project):
        def stamp(path):
            try:
                return path, os.path.getmtime(path)
            except OSError:
                return path, None
        inp, st = project.inputs, project.settings
        double = st.track_mode == 'double'         # 복선은 부본선 레일의 구조물을 중심 간격만큼 옮겨 읽는다
        track = double and ((st.track_index or {}).get('sub'), track_sides(st)['sub'][1])
        return (track, stamp(inp.alignment_path), stamp(inp.structure_excel_path), inp.structure_station_offset,
                stamp(inp.route_path), inp.object_root, st.target_directory,
                tuple((k, stamp(v)) for k, v in sorted(inp.section_paths.items())))


def _spots(project, data, signs, xy):
    """ScatterPlotItem 점 목록. xy(sign, placement) → (x, y)"""
    spots = []
    for sign in signs:
        for pl in data.placements(sign, project.settings):
            x, y = xy(sign, pl)
            spots.append({'pos': (x, y), 'data': sign.id, 'brush': pg.mkBrush(KIND_COLOR[sign.kind]),
                          'symbol': SOURCE_SYMBOL.get(sign.source, 'o'), 'size': 8, 'pen': pg.mkPen('w')})
    return spots


class _PlotView(pg.PlotWidget):
    sign_clicked = Signal(str)
    add_requested = Signal(float)          # 오른쪽 클릭 → '여기에 표지판 추가' (측점)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.showGrid(x=True, y=True, alpha=0.15)
        self.signs_item = pg.ScatterPlotItem(hoverable=True, tip=self._tip)
        self.signs_item.sigClicked.connect(self._clicked)
        self.selected_item = pg.ScatterPlotItem(size=16, pen=SELECT_PEN, brush=None, symbol='o')
        self.signs_item.setZValue(10)
        self.selected_item.setZValue(11)
        self.message = pg.TextItem('', color='#777', anchor=(0.5, 0.5))
        self.addItem(self.message, ignoreBounds=True)
        self.project = None
        self.data = None
        self.selected: list[str] = []
        self._static = []
        # pyqtgraph 기본 메뉴 대신: 여기에 표지판 추가 / 전체 보기
        self.getViewBox().setMenuEnabled(False)
        self.scene().sigMouseClicked.connect(self._scene_clicked)

    def station_at(self, x: float, y: float) -> float | None:
        """보기 좌표 → 측점 (하위 클래스). 선로가 없으면 None"""
        return None

    def _scene_clicked(self, ev):
        if ev.button() != Qt.RightButton or ev.isAccepted():
            return
        ev.accept()
        p = self.getViewBox().mapSceneToView(ev.scenePos())
        self.show_menu(self.context_menu(p.x(), p.y()), ev.screenPos().toPoint())

    def show_menu(self, menu: QMenu, pos):
        menu.exec(pos)

    def context_menu(self, x: float, y: float) -> QMenu:
        menu = QMenu(self)
        station = self.station_at(x, y)
        if station is not None:
            action = menu.addAction(f'여기에 표지판 추가 (측점 {station:,.1f})')
            action.triggered.connect(lambda checked=False, s=station: self.add_requested.emit(s))
            menu.addSeparator()
        menu.addAction('전체 보기', self.autoRange)
        return menu

    def _tip(self, x, y, data):
        sign = self.project.find(data) if self.project else None
        if not sign:
            return ''
        no = '' if sign.kind == '거리표' else f' {"IP" if sign.kind == "곡선표" else "VIP"}{sign.no}'
        return f'{sign.kind}{no} {sign.point}\n측점 {sign.station:g} (표지 {sign.label_station:g})\n{sign.structure}'

    def _clicked(self, item, points, ev=None):
        if len(points):
            self.sign_clicked.emit(points[0].data())

    def _clear_static(self):
        for item in self._static:
            self.removeItem(item)
        self._static = []

    def _add_static(self, item):
        self.addItem(item)
        self._static.append(item)
        return item

    def show_message(self, text):
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def set_selection(self, ids):
        self.selected = list(ids)
        self._update_selected()


class PlanView(_PlotView):
    """평면도: 선로 중심선, 교량·터널, 표지판 (설치 위치)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAspectLocked(True)
        self.setLabel('bottom', 'X (m)')
        self.setLabel('left', 'Y (m)')
        self.addItem(self.signs_item)
        self.addItem(self.selected_item)

    def rebuild(self, project, data: ViewData):
        self.project, self.data = project, data
        self._clear_static()
        g = data.geometry
        self.show_message('' if g else data.message)
        if not g:
            self.signs_item.clear()
            self.selected_item.clear()
            return
        xs, ys, _, _ = g.polyline()
        self._add_static(pg.PlotDataItem(xs, ys, pen=pg.mkPen('#555', width=1.5)))
        for name, spans in data.spans.items():
            pen = pg.mkPen(STRUCT_COLOR[name], width=6)
            for s, e in spans:
                px, py, _, _ = g.polyline(s, e)
                fs, fe = g.frame(s), g.frame(e)
                self._add_static(pg.PlotDataItem([fs.x] + px + [fe.x], [fs.y] + py + [fe.y], pen=pen))
        # km 표시
        for km in range(math.ceil(g.start / 1000), math.floor(g.end / 1000) + 1):
            f = g.frame(km * 1000.0)
            label = self._add_static(pg.TextItem(f'{km}k', color='#888', anchor=(0, 1)))
            label.setPos(f.x, f.y)
        self.update_signs()
        self.autoRange()

    def station_at(self, x, y):
        g = self.data.geometry if self.data else None
        return round(g.nearest_station(x, y)[0], 1) if g else None

    def update_signs(self):
        g = self.data.geometry if self.data else None
        if not g:
            return
        self.signs_item.setData(_spots(self.project, self.data, self.project.signs,
                                       lambda s, pl: pl.world[:2]))
        self._update_selected()

    def _update_selected(self):
        g = self.data.geometry if self.data else None
        if not g or not self.project:
            return
        pts = [pl.world[:2] for sid in self.selected if (s := self.project.find(sid))
               for pl in self.data.placements(s, self.project.settings)]
        self.selected_item.setData(pos=pts)
        if pts:
            self._ensure_visible(pts)

    def _ensure_visible(self, pts):
        (x0, x1), (y0, y1) = self.viewRange()
        if all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in pts):
            return
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        w, h = max(x1 - x0, 200), max(y1 - y0, 200)
        self.setRange(xRange=(cx - w / 2, cx + w / 2), yRange=(cy - h / 2, cy + h / 2), padding=0)


class ProfileView(_PlotView):
    """종단도: 레일면·지면 높이, 교량·터널 구간, 표지판 (측점)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setLabel('bottom', '측점 (m)')
        self.setLabel('left', '높이 (m)')
        self.addItem(self.signs_item)
        self.addItem(self.selected_item)

    def rebuild(self, project, data: ViewData):
        self.project, self.data = project, data
        self._clear_static()
        g = data.geometry
        self.show_message('' if g else data.message)
        if not g:
            self.signs_item.clear()
            self.selected_item.clear()
            return
        sts = g.stations
        rail = [r.z for r in g.rows]
        ground = [r.z - r.height for r in g.rows]
        self._add_static(pg.PlotDataItem(sts, ground, pen=pg.mkPen('#a1887f', width=1)))
        self._add_static(pg.PlotDataItem(sts, rail, pen=pg.mkPen('#333', width=1.5)))
        # 교량·터널 구간: 고정 높이 사각형 (LinearRegionItem 의 무한선은 보기 범위가 바뀔 때마다 다시 계산돼 무겁다)
        lo, hi = min(rail + ground), max(rail + ground)
        for name, spans in data.spans.items():
            if not spans:
                continue
            r, gg, b = STRUCT_COLOR[name]
            bars = pg.BarGraphItem(x0=[s for s, _ in spans], x1=[e for _, e in spans], y0=lo, y1=hi,
                                   brush=pg.mkBrush(r, gg, b, 40), pen=pg.mkPen(r, gg, b, 90))
            bars.setZValue(-10)
            self._add_static(bars)
        self.update_signs()
        self.autoRange()

    def update_signs(self):
        g = self.data.geometry if self.data else None
        if not g:
            return
        seen, spots = set(), []
        for spot in _spots(self.project, self.data, self.project.signs, lambda s, pl: (s.station, g.frame(s.station).z)):
            key = (spot['data'], spot['pos'])
            if key not in seen:          # 복선이어도 종단에는 한 점
                seen.add(key)
                spots.append(spot)
        self.signs_item.setData(spots)
        self._update_selected()

    def station_at(self, x, y):
        return round(x, 1) if self.data and self.data.geometry else None

    def _update_selected(self):
        g = self.data.geometry if self.data else None
        if not g or not self.project:
            return
        pts = [(s.station, g.frame(s.station).z) for sid in self.selected if (s := self.project.find(sid))]
        self.selected_item.setData(pos=pts)
        if pts:
            (x0, x1), _ = self.viewRange()
            if not all(x0 <= p[0] <= x1 for p in pts):
                w = max(x1 - x0, 500)
                c = sum(p[0] for p in pts) / len(pts)
                self.setXRange(c - w / 2, c + w / 2, padding=0)


def mesh_outline(parts, transform):
    """메시 면 테두리를 NaN 으로 끊은 (xs, ys) — transform(v) → (x, y)"""
    xs, ys = [], []
    for part in parts:
        pts = [transform(v) for v in part.vertices]
        for face in part.faces:
            for i in face + face[:1]:
                xs.append(pts[i][0])
                ys.append(pts[i][1])
            xs.append(np.nan)
            ys.append(np.nan)
    return xs, ys


class SectionView(_PlotView):
    """횡단: 고른 표지판 자리에서 진행 방향으로 본 모습 (선로 좌표: 오른쪽 +x, 위 +y)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAspectLocked(True)
        self.setLabel('bottom', '선로 중심에서 거리 x (m, 오른쪽 +)')
        self.setLabel('left', '레일면 기준 높이 y (m)')
        self.info = QLabel(self)
        self.info.setStyleSheet('background: rgba(255,255,255,210); color: #222; padding: 4px;')
        self.info_right = False
        self._place_info()

    def _place_info(self):
        self.info.move(max(70, self.width() - self.info.width() - 12) if self.info_right else 70, 8)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'info_right'):       # 만드는 중에도 불린다
            self._place_info()

    def rebuild(self, project, data: ViewData):
        self.project, self.data = project, data
        self.update_signs()

    def update_signs(self):
        self._clear_static()
        self.info.hide()
        project, g = self.project, self.data.geometry if self.data else None
        sign = next((s for sid in self.selected if (s := project.find(sid))), None) if project else None
        if not sign:
            self.show_message('테이블이나 평면·종단에서 표지판을 고르세요.')
            return
        self.show_message('')
        frame = g.frame(sign.station) if g else None
        settings = project.settings
        if g:
            placements = self.data.placements(sign, settings)
        else:   # 좌표 없는 선형이어도 횡단은 그릴 수 있다 (선로 좌표만 쓴다)
            placements = TrackGeometry.placements(_FlatGeometry(), sign, settings)
        # 선로: 본선 중심 0, 복선이면 상선 중심
        sides = self.data.sections.sides_at(settings, sign.station) if self.data else track_sides(settings)
        center_of = {track: center for track, (_, center) in sides.items()}
        centers = list(center_of.values())
        span = max(abs(center_of[p.track] + p.x) for p in placements) + 2.5
        # 지면: 토공에서만 (교량은 한참 아래, 터널은 height 가 위 지형까지라 횡단 축척을 망친다)
        # 구조물 오브젝트가 있으면 실제 단면을 그리고, 없으면 토공만 지면선
        ground = -(frame.z - frame.ground) if frame else None
        section = self.data.sections.scene_at(sign.station, sign.structure) if self.data else []
        others = self.data.sections.rail_positions(sign.station) if self.data else {}
        span = max([span] + [abs(x) + 2.5 for x, _ in others.values() if abs(x) <= SIDING_VIEW])
        self._draw_structure(section, span)
        if not section and sign.structure == '토공' and ground is not None and abs(ground) <= 8:
            self._add_static(pg.PlotDataItem([-span, span], [ground, ground], pen=pg.mkPen('#a1887f', width=2)))
        for c, h, color in [(c, 0.0, '#8d6e63') for c in centers] + [(x, y, '#bcaaa4') for x, y in others.values()]:
            self._add_static(pg.PlotDataItem([c - 1.3, c + 1.3], [h - 0.2, h - 0.2], pen=pg.mkPen(color, width=5)))
            for side in (-1, 1):
                self._add_static(pg.ScatterPlotItem([c + side * GAUGE / 2], [h], symbol='s', size=7,
                                                    brush=pg.mkBrush('#424242'), pen=None))
        for rail, (x, y) in others.items():
            label = pg.TextItem(f'레일 {rail}', color='#6d4c41', anchor=(0.5, 0))
            label.setPos(x, y - 0.3)
            self._add_static(label)
        parts = template_mesh(sign.kind, settings.alignment_type, sign.template, sign.pole) if settings.alignment_type else []
        lines = []
        walls = self.data.sections.walls_at(sign.station, sign.structure) if section else []
        if section and sign.fit_note.startswith(SIDING_WALL):
            walls = self.data.sections.scene_walls_at(sign.station, sign.structure)
        for pl in placements:
            center = center_of[pl.track]          # placement 의 x 는 자기 선로 기준
            if parts:
                xs, ys = mesh_outline(parts, lambda v, pl=pl: pl.local_to_track(*v)[:2])
                xs = [x + center for x in xs]
                self._add_static(pg.PlotDataItem(xs, ys, connect='finite',
                                                 pen=pg.mkPen(KIND_COLOR[sign.kind], width=1.2)))
            else:
                self._add_static(pg.ScatterPlotItem([center + pl.x], [pl.y], size=12, brush=pg.mkBrush(KIND_COLOR[sign.kind])))
            self._add_static(pg.ScatterPlotItem([center + pl.x], [pl.y], symbol='+', size=14, pen=SELECT_PEN))
            line = f'{"상선" if pl.track == "sub" else "본선"} x {pl.x:g}, y {pl.y:g}, 회전 {pl.rotation:g}°'
            if section:
                line += _clearance(section, walls, sign, pl, settings.alignment_type, center)
            if others:
                rail = min(others, key=lambda r: abs(others[r][0] - center - pl.x))
                gap = abs(others[rail][0] - center - pl.x)
                line += (f' · ⚠ 레일 {rail} 중심에서 {gap:.2f}m (건축한계 {TRACK_CLEARANCE:g}m 안)' if gap < TRACK_CLEARANCE
                         else f' · 레일 {rail} 중심에서 {gap:.2f}m')
            lines.append(line)
        default = '' if (sign.x is None and sign.y is None) else ' (표지판별 값)'
        if sign.fit_note:
            lines.append(('⚠ ' if sign.fit_failed or sign.fit_far else '') + sign.fit_note)
        if sign.rail_note:
            lines.append(('⚠ ' if sign.rail_failed else '') + sign.rail_note)
        header = (f'{sign.kind} {sign.point} · 측점 {sign.station:g} · {sign.structure} · {sign.template}'
                  f'{"" if parts else " (메시 없음)"}')
        if section:
            names = self.data.sections.scene_paths(sign.station, sign.structure)
            lines.append('단면: ' + ', '.join(os.path.basename(p) for p in names))
        if 'sub' in center_of:
            known = self.data is not None and self.data.sections.sub_center(sign.station) is not None
            lines.append(f'선로 간격 {abs(center_of["sub"]):.2f}m ({"노선 파일" if known else "설정값"})')
        if self.data and (missing := self.data.sections.missing_at(sign.station, scene=True)):
            lines.append('⚠ 단면 오브젝트를 읽지 못함: ' + ', '.join(missing))
            lines += [f'    {text}' for text in dict.fromkeys(self.data.sections.problem(p) for p in missing[:2])]
        self.info.setText('\n'.join([header] + lines) + default)
        self.info.adjustSize()
        self.info_right = placements[0].x < 0 and len(placements) == 1      # 표지판을 가리지 않게 반대쪽에
        self._place_info()
        self.info.show()
        if section:       # 비탈·교각까지 다 보이면 표지판이 너무 작아진다
            tops = [y for a, b, _ in section for x, y in (a, b) if abs(x) <= span and y <= 9]
            room = 2.4 if others else 0.3       # 대피선까지 보이면 축척이 작아져 정보 글이 표지판을 가린다
            self.setRange(xRange=(-span, span), yRange=(-2.0, max(tops + [3.0]) + room), padding=0.02)
        else:
            self.autoRange(padding=0.15)

    def _draw_structure(self, section, span):
        for grass, color in ((True, '#7cb342'), (False, '#78909c')):
            xs, ys = [], []
            for a, b, texture in section:
                if ('grass' in texture.lower()) == grass and min(abs(a[0]), abs(b[0])) <= span + 10:
                    xs += [a[0], b[0]]
                    ys += [a[1], b[1]]
            if xs:
                self._add_static(pg.PlotDataItem(xs, ys, connect='pairs', pen=pg.mkPen(color, width=2)))

    def _update_selected(self):
        self.update_signs()


def _clearance(section, walls, sign, placement, alignment_type, center=0.0) -> str:
    """표지판과 구조물의 간격: 터널은 표지판 뒷면에서 벽까지, 나머지는 기둥 아래에서 바닥까지"""
    side = -1 if placement.x < 0 else 1
    if sign.structure == '터널':
        profile = plate_profile(sign, alignment_type)
        y = placement.y + profile[0][0]
        wall = wall_distance(walls, side, y, center)
        touch = fit_distance(walls, side, profile, placement.y, center)
        if wall is None or touch is None:
            return ''
        gap = touch - abs(placement.x)
        state = '벽에 맞음' if abs(gap) < 0.05 else f'벽에서 {gap:.2f}m 떨어짐' if gap > 0 else f'⚠ 벽 속 {-gap:.2f}m'
        return f' · 높이 {y:.2f}m 벽 x {side * wall:.2f} ({state})'
    if sign.platform is not None:
        return f' · 승강장 바닥 y {sign.platform:.2f} 위'
    floor = floor_height(section, center + placement.x, placement.y - sign.pole + 0.3)
    if floor is None:
        return ' · ⚠ 아래에 바닥이 없음'
    gap = placement.y - sign.pole - floor
    state = '바닥에 맞음' if abs(gap) < 0.05 else f'⚠ 바닥에서 {gap:.2f}m 떠 있음' if gap > 0 else f'바닥에 {-gap:.2f}m 묻힘'
    return f' · 바닥 y {floor:.2f} ({state})'


class _FlatGeometry:
    """좌표 없는 선형용 — placements 만 쓴다"""

    def frame(self, station):
        from project.geometry import Frame
        return Frame(0.0, 0.0, 0.0, 0.0, -0.6)


class View3D(QWidget):
    """고른 표지판 주변 3D (pyqtgraph.opengl). 처음 열 때 만든다."""
    sign_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.view = None
        self.notice = QLabel('3D 뷰는 탭을 열면 만듭니다.')
        self.notice.setAlignment(Qt.AlignCenter)
        self.layout_.addWidget(self.notice)
        self.project = None
        self.data = None
        self.selected = []
        self._items = []
        self.error = ''

    def ensure_view(self) -> bool:
        if self.view is not None:
            return True
        if self.error:
            return False
        try:
            import pyqtgraph.opengl as gl
            self.gl = gl
            self.view = gl.GLViewWidget()
            self.view.setBackgroundColor('#e9edf1')
        except Exception as e:       # OpenGL 없음
            self.error = f'3D 뷰를 쓸 수 없습니다 (OpenGL): {e}'
            self.notice.setText(self.error)
            return False
        self.layout_.addWidget(self.view)
        self.notice.hide()
        return True

    def rebuild(self, project, data):
        self.project, self.data = project, data
        self.update_signs()

    def set_selection(self, ids):
        self.selected = list(ids)
        self.update_signs()

    def update_signs(self):
        if self.view is None or not self.project:
            return
        for item in self._items:
            self.view.removeItem(item)
        self._items = []
        g = self.data.geometry if self.data else None
        if not g:
            self.notice.setText(self.data.message if self.data else '')
            self.notice.show()
            return
        self.notice.hide()
        sel = next((s for sid in self.selected if (s := self.project.find(sid))), None)
        center = sel.station if sel else g.start
        origin = g.frame(center)
        o = np.array([origin.x, origin.y, origin.z])
        gl = self.gl

        def add(item):
            self.view.addItem(item)
            self._items.append(item)

        lo, hi = center - RANGE_3D, center + RANGE_3D
        for off in (-GAUGE / 2, GAUGE / 2):
            xs, ys, zs, _ = g.polyline(lo, hi, track_offset=off)
            if len(xs) > 1:
                pts = np.column_stack([xs, ys, zs]) - o
                add(gl.GLLinePlotItem(pos=pts, color=(0.3, 0.3, 0.3, 1), width=2, antialias=True))
        if sel:
            self._add_other_rails(add, g, sel, o)
        verts, faces, colors = [], [], []
        settings = self.project.settings
        for sign in self.project.signs:
            if not lo <= sign.station <= hi or not settings.alignment_type:
                continue
            parts = template_mesh(sign.kind, settings.alignment_type, sign.template, sign.pole)
            highlight = sel is not None and sign.id == sel.id
            for pl in self.data.placements(sign, settings):
                for part in parts:
                    base = len(verts)
                    verts.extend(np.array(pl.local_to_world(*v)) - o for v in part.vertices)
                    color = (1.0, 0.6, 0.0, 1.0) if highlight else _face_color(sign.kind, part)
                    for tri in part.triangles():
                        faces.append([base + i for i in tri])
                        colors.append(color)
        if faces:
            mesh = gl.MeshData(vertexes=np.array(verts, dtype=float), faces=np.array(faces),
                               faceColors=np.array(colors, dtype=float))
            add(gl.GLMeshItem(meshdata=mesh, smooth=False, drawEdges=False, shader=None))
        if sel:
            self._add_structures(add, g, sel, o)
        grid = gl.GLGridItem(color=(120, 120, 120, 90))
        grid.setSize(2 * RANGE_3D, 2 * RANGE_3D)
        grid.setSpacing(10, 10)
        grid.translate(0, 0, origin.ground - origin.z)
        add(grid)
        self.view.setCameraPosition(distance=25 if sel else 200, elevation=15,
                                    azimuth=math.degrees(origin.bearing) + 200)


    def _add_other_rails(self, add, g, sel, o):
        """상선과 대피선·건넘선 레일"""
        points = []
        first = math.floor((sel.station - RANGE_3D) / BLOCK)
        for block in range(first, math.floor((sel.station + RANGE_3D) / BLOCK) + 1):
            a, b = g.frame(block * BLOCK), g.frame((block + 1) * BLOCK)
            sections = self.data.sections
            places = [p for rail, p in sections.other_rails(block * BLOCK).items()
                      if sections.route.is_track(block * BLOCK, rail)]
            if 'sub' in (sides := track_sides(self.project.settings)):
                x0, x1 = sections.sub_place(block * BLOCK) or (sides['sub'][1],) * 2
                places.append((x0, 0.0, x1, 0.0))
            for x0, y0, x1, y1 in places:
                for off in (-GAUGE / 2, GAUGE / 2):
                    for f, x, y in ((a, x0 + off, y0), (b, x1 + off, y1)):
                        points.append((f.x + f.right[0] * x - o[0], f.y + f.right[1] * x - o[1], f.z + y - o[2]))
        if points:
            add(self.gl.GLLinePlotItem(pos=np.array(points), color=(0.55, 0.45, 0.4, 1), width=2, mode='lines', antialias=True))

    def _add_structures(self, add, g, sel, o):
        """표지판 앞뒤 구조물 메시 (25m 블록마다). 안쪽 표지판이 보이도록 반투명"""
        verts, faces, colors, base = [], [], [], 0
        first = math.floor((sel.station - RANGE_STRUCTURE_3D) / BLOCK)
        for block in range(first, math.floor((sel.station + RANGE_STRUCTURE_3D) / BLOCK) + 1):
            station = block * BLOCK
            f = g.frame(station)
            (fx, fy), (rx, ry) = f.forward, f.right
            mid = station + BLOCK / 2
            structure = next((k for k, spans in self.data.spans.items() for s, e in spans if s <= mid <= e), '토공')
            parts = self.data.sections.scene_parts(station, structure)
            platform = len(parts) - len(self.data.sections.platform_parts(station))
            for n, part in enumerate(parts):
                v = np.array(part.vertices, dtype=float)
                verts.append(np.column_stack([f.x + rx * v[:, 0] + fx * v[:, 2], f.y + ry * v[:, 0] + fy * v[:, 2],
                                              f.z + v[:, 1]]) - o)
                color = (0.42, 0.62, 0.3, 0.45) if 'grass' in part.texture.lower() else (0.5, 0.56, 0.6, 0.22)
                if n >= platform:              # 승강장은 노반에 묻혀 보이지 않게 진하게
                    color = (0.78, 0.74, 0.62, 0.8)
                for tri in part.triangles():
                    faces.append([base + i for i in tri])
                    colors.append(color)
                base += len(v)
        if faces:
            mesh = self.gl.MeshData(vertexes=np.vstack(verts), faces=np.array(faces), faceColors=np.array(colors))
            add(self.gl.GLMeshItem(meshdata=mesh, smooth=False, drawEdges=False, shader=None,
                                   glOptions='translucent'))


def _face_color(kind, part):
    """표지 이미지(png) 면은 종류 색, 재질 사진(jpg)은 회색, 나머지는 메시 색 (흰색은 배경에 묻히므로 회색)"""
    texture = part.texture.lower()
    if texture.endswith('.jpg'):          # 재질 사진 (기둥 금속, 알루미늄 테두리, 콘크리트 기초)
        return (0.62, 0.64, 0.66, 1.0)
    if texture.endswith('.png'):          # 표지 이미지
        c = KIND_COLOR[kind].lstrip('#')
        return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (1.0,)
    r, g, b, a = (v / 255 for v in part.color)
    if min(r, g, b) > 0.9:
        r = g = b = 0.75
    return (r, g, b, a)


class ViewportPanel(QTabWidget):
    """평면·종단·횡단·3D 탭"""
    sign_clicked = Signal(str)
    add_requested = Signal(float)          # 평면·종단 오른쪽 클릭 메뉴 → 그 측점에 표지판 추가

    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project
        self.data = ViewData()
        self.plan = PlanView()
        self.profile = ProfileView()
        self.section = SectionView()
        self.view3d = View3D()
        for view, name in ((self.plan, '평면'), (self.profile, '종단'), (self.section, '횡단'), (self.view3d, '3D')):
            self.addTab(view, name)
            view.sign_clicked.connect(self.sign_clicked)
        for view in (self.plan, self.profile):
            view.add_requested.connect(self.add_requested)
        self.currentChanged.connect(self._tab_changed)
        self.selected: list[str] = []
        self.reload()

    def views(self):
        return self.plan, self.profile, self.section, self.view3d

    def set_project(self, project: Project):
        self.project = project
        self.data.key = None
        self.reload()

    def reload(self):
        """입력(선형·구조물)·설정이 바뀌었을 때 — 다시 읽고 다시 그린다"""
        self.data.load(self.project)
        for view in self.views():
            view.rebuild(self.project, self.data)

    def update_signs(self):
        """표지판 목록·속성이 바뀌었을 때"""
        for view in self.views():
            view.update_signs()

    def set_selection(self, ids):
        self.selected = list(ids)
        for view in self.views():
            view.set_selection(ids)
        if ids and self.currentWidget() is self.section:
            self.section.update_signs()

    def _tab_changed(self, index):
        if self.widget(index) is self.view3d and self.view3d.ensure_view():
            self.view3d.rebuild(self.project, self.data)
