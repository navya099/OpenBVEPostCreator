"""터널 표지판 x 자동 맞춤 (가상 터널 단면)"""
import pytest

from common.bve_syntax import rotation_for
from kmpost.syntax_factory import KMBVESyntaxFactory
from model.sign import Sign
from project.fitting import fit_distance, fit_signs, plate_profile
from project.project import DEFAULT_OFFSET, Project
from project.structures import StructureSections, wall_distance, wall_parts
from test_structures import TUNNEL, _extrude, route  # noqa: F401  (route 는 fixture)

DOUBLE = [(-3.5, -0.5), (-3.5, 6.0), (7.9, 6.0), (7.9, -0.5)]      # 상선 중심 +4.3 → 오른쪽 벽까지 3.6


def tunnel_sign(station=1110.0, **kw):
    return Sign('거리표', station=station, label_station=station, point='km표', structure='터널', **kw)


def make(tmp_path, *csv, **settings):
    path = tmp_path / 'tunnel.csv'
    path.write_text('\n'.join(csv), encoding='utf-8')
    p = Project()
    p.inputs.section_paths = {'터널': str(path)}
    p.settings.alignment_type, p.settings.offset = '준고속철도', dict(DEFAULT_OFFSET)
    for k, v in settings.items():
        setattr(p.settings, k, v)
    p.signs = [tunnel_sign()]
    return p


def fit(p):
    return fit_signs(p, StructureSections.from_project(p))


def test_fits_each_side_without_entering_wall(tmp_path):
    p = make(tmp_path, _extrude(TUNNEL))
    sign = p.signs[0]
    assert (r := fit(p)).fitted == 1 and r.failed == 0
    assert sign.offset(p.settings.offset) == (pytest.approx(2.8, abs=0.002), 0.0)       # 판 아래 끝 2.0m
    p.settings.track_direction = {'main': 1, 'sub': None}
    fit(p)
    assert sign.fit['main'] == pytest.approx(3.2, abs=0.002)
    p.settings.offset['터널'] = (4.546, 1.0)                                            # 높이를 올리면 벽도 달라진다
    fit(p)
    assert sign.fit['main'] == pytest.approx(3.3, abs=0.002)


def test_back_of_plate_touches_inward_leaning_wall():
    wall = [((-3.0, 0.0), (-2.0, 4.0), '')]
    assert fit_distance(wall, -1, ((2.0, 0.0), (3.0, 0.0))) == pytest.approx(2.25)     # 위쪽이 먼저 닿는다
    assert fit_distance(wall, -1, ((2.0, -0.06),)) == pytest.approx(2.44)              # 뒷면이 원점보다 벽 쪽
    assert fit_distance(wall, -1, ((5.0, 0.0),)) is None


def test_small_objects_are_not_walls(tmp_path):
    cable = _extrude([(-2.2, 1.9), (-2.2, 2.1)])
    p = make(tmp_path, _extrude(TUNNEL), cable)
    section = StructureSections.from_project(p).section_at(1110, '터널')
    assert wall_distance(section, -1, 2.0) == pytest.approx(2.2)
    assert wall_distance(wall_parts(section), -1, 2.0) == pytest.approx(2.8)
    fit(p)
    assert p.signs[0].fit['main'] == pytest.approx(2.8, abs=0.002)


def test_double_track_fits_each_track(tmp_path):
    p = make(tmp_path, _extrude(DOUBLE), track_mode='double', track_distance=4.3,
             track_direction={'main': -1, 'sub': 1}, track_index={'main': 0, 'sub': 1})
    fit(p)
    sign, offset = p.signs[0], p.settings.offset
    assert sign.offset(offset)[0] == pytest.approx(3.5, abs=0.002)
    assert sign.offset(offset, 'sub')[0] == pytest.approx(3.6, abs=0.002)
    text = KMBVESyntaxFactory.create_km_post_data(1, sign, 'double', sign.offset(offset), {'main': 0, 'sub': 1},
                                                  {'main': -1, 'sub': 1}, sign.offset(offset, 'sub'))
    assert ';-3.5;' in text and ';3.6;' in text


def test_far_wall_is_reported(tmp_path):
    p = make(tmp_path, _extrude(DOUBLE), track_direction={'main': 1, 'sub': None})     # 옆 선로 너머 7.9m
    r = fit(p)
    sign = p.signs[0]
    assert (r.fitted, r.failed) == (0, 1) and sign.fit_failed and '7.9m' in sign.fit_note
    assert sign.offset(p.settings.offset) == DEFAULT_OFFSET['터널']


def test_untouched_cases(tmp_path):
    p = make(tmp_path, _extrude(TUNNEL))
    p.signs = [tunnel_sign(x=4.0), tunnel_sign(), Sign('거리표', station=0, label_station=0, point='km표')]
    r = fit(p)
    assert [s.fit != {} for s in p.signs] == [False, True, False] and r.fitted == 1
    assert p.signs[0].offset(p.settings.offset)[0] == 4.0
    assert 'fit' not in p.signs[1].to_dict() and Sign.from_dict(p.signs[1].to_dict()) == p.signs[1]
    p.settings.tunnel_fit = False
    assert fit(p).fitted == 0 and p.signs[1].fit == {}
    p.settings.tunnel_fit, p.inputs.section_paths = True, {}
    r = fit(p)                                             # 단면을 지정하지 않으면 경고도 없다
    assert (r.fitted, r.failed) == (0, 0)
    p.inputs.route_path = str(tmp_path / '없음.csv')       # 지정했는데 못 읽으면 알린다
    r = fit(p)
    assert r.failed == 1 and p.signs[1].fit_failed


def test_portal_borrows_near_block(route):  # noqa: F811
    p = Project()
    p.inputs.route_path = route
    p.settings.alignment_type, p.settings.offset = '준고속철도', dict(DEFAULT_OFFSET)
    p.signs = [tunnel_sign(1200), tunnel_sign(1060), tunnel_sign(1000)]     # 터널 단면은 1100~1200
    r = fit(p)
    assert (r.fitted, r.borrowed, r.failed) == (2, 2, 1)
    assert '1199.5' in p.signs[0].fit_note and '1100.5' in p.signs[1].fit_note


@pytest.mark.parametrize('kind,point', [('거리표', 'km표'), ('곡선표', 'SP'), ('기울기표', 'VIP')])
def test_mounted_plate_stays_inside(tmp_path, kind, point):
    """실제 템플릿을 놓았을 때 모든 꼭짓점이 벽 안쪽 (양쪽 설치)"""
    from infrastructure.csvmesh import template_mesh
    from project.geometry import Frame, Placement
    p = make(tmp_path, _extrude(TUNNEL))
    p.signs = [sign := Sign(kind, station=1110, label_station=1110, point=point, structure='터널')]
    assert len(plate_profile(sign, '준고속철도')) > 1
    for side in (-1, 1):
        p.settings.track_direction = {'main': side, 'sub': None}
        fit(p)
        pl = Placement('main', Frame(0, 0, 0, 0, 0), side * sign.fit['main'], 0.0, rotation_for(side))
        walls = StructureSections.from_project(p).walls_at(1110, '터널')
        gaps = []
        for part in template_mesh(kind, '준고속철도', sign.template):
            for v in part.vertices:
                x, y, _ = pl.local_to_track(*v)
                gaps.append(wall_distance(walls, side, y) - abs(x))
        assert -0.001 <= min(gaps) <= 0.002


def test_window_fits_and_keeps_typed_x(route, request, tmp_path):  # noqa: F811
    pytest.importorskip('PySide6')
    pytest.importorskip('pyqtgraph')
    pytest.importorskip('pytestqt')
    qtbot = request.getfixturevalue('qtbot')
    from PySide6.QtCore import Qt
    from qtui.main_window import MainWindow, new_project
    from qtui.sign_model import Column
    p = new_project()
    p.settings.alignment_type = '준고속철도'
    p.signs = [tunnel_sign(), tunnel_sign(1000)]
    w = MainWindow(p)
    qtbot.addWidget(w)
    w.confirm_discard = lambda: True
    cell = lambda row: w.model.index(row, Column.X)
    assert w.model.data(cell(0)) == '4.546'
    w.table.select_ids([p.signs[0].id])
    p.inputs.route_path = route
    w.inputs.changed.emit()
    assert w.table.selected_ids() == [p.signs[0].id]
    assert w.model.data(cell(0)) == '2.8' and w.model.data(cell(1)) == '⚠ 4.546'
    assert '벽에 맞음' in w.viewports.section.info.text()
    assert '자동 맞춤 1개' in w.log_view.toPlainText() and '기본 오프셋 사용 1개' in w.log_view.toPlainText()
    assert '벽을 찾지 못함' in w.model.data(cell(1), Qt.ToolTipRole)
    w.model.setData(cell(0), '4')
    assert w.model.data(cell(0)) == '4' and p.signs[0].fit == {}
    w.on_reset_offset()
    assert w.model.data(cell(0)) == '2.8'
    w.model.setData(w.model.index(0, Column.STRUCTURE), '토공')            # 구조물을 바꾸면 맞춤도 풀린다
    assert w.model.data(cell(0)) == '3.3'
