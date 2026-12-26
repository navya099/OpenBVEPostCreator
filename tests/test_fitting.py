"""터널 표지판 x 자동 맞춤 (가상 터널 단면)"""
import os

import pytest

from common.bve_syntax import rotation_for
from kmpost.syntax_factory import KMBVESyntaxFactory
from model.sign import Sign
from project.fitting import fit_distance, fit_signs, plate_profile, pole_radius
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


# ── 토공 기둥 ────────────────────────────────────────────────
GROUND = [(-6.0, -3.0), (-4.0, -0.7), (4.0, -0.7), (6.0, -3.0)]
POLE = 'Metal_Corrogated_Shiny.jpg'


def ground_project(tmp_path, points=GROUND, **settings):
    p = make(tmp_path, _extrude(points, 'grass.jpg'), **settings)
    p.inputs.section_paths = {'토공': p.inputs.section_paths['터널']}
    p.signs = [Sign('거리표', station=1110, label_station=1110, point='km표')]
    return p


def _ys(parts, texture):
    return [v[1] for part in parts if part.texture == texture for v in part.vertices]


@pytest.mark.parametrize('alignment', ['도시철도', '일반철도', '준고속철도', '고속철도'])
@pytest.mark.parametrize('kind,point', [('거리표', 'km표'), ('거리표', 'm표'), ('곡선표', 'SP'), ('곡선표', 'PC'),
                                        ('기울기표', 'BVC'), ('기울기표', 'VIP')])
def test_pole_extends_only_pole_and_base(alignment, kind, point):
    """판은 그대로, 기둥 아래 끝과 기초만 내려간다 (모든 토공 템플릿)"""
    from infrastructure.csvmesh import template_mesh
    before = template_mesh(kind, alignment, f'{point}_토공용')
    after = template_mesh(kind, alignment, f'{point}_토공용', 0.7)
    assert len(before) == len(after)
    if not before:                                            # 의도적으로 빈 템플릿
        return
    assert min(_ys(after, POLE)) == pytest.approx(min(_ys(before, POLE)) - 0.7, abs=1e-4)
    assert max(_ys(after, POLE)) == pytest.approx(max(_ys(before, POLE)), abs=1e-4)
    for a, b in zip(before[2:], after[2:]):                    # 기둥(옆면·끝면) 다음: 기초·판
        shift = {round(v[1] - w[1], 3) for v, w in zip(a.vertices, b.vertices)}
        base = max(v[1] for v in a.vertices) <= 0.41
        assert shift == {0.7 if base else 0.0}


def test_pole_reaches_ground(tmp_path):
    p = ground_project(tmp_path)
    r = fit(p)
    sign = p.signs[0]
    assert (r.poles, r.poles_failed) == (1, 0) and sign.pole == pytest.approx(0.7)
    assert sign.offset(p.settings.offset) == (3.3, 0.0)       # x·y 는 그대로
    sign.x, sign.y = 5.0, 0.5                                 # 비탈 위, 판을 올린 자리에서도 바닥까지
    fit(p)
    assert sign.pole == pytest.approx(0.5 + 1.85)
    sign.x, sign.y = None, -0.7
    fit(p)
    assert sign.pole == 0.0
    sign.y = -0.8                                             # 바닥이 조금 높으면 줄인다
    fit(p)
    assert sign.pole == pytest.approx(-0.1)
    assert 'pole' not in sign.to_dict()
    p.settings.pole_fit = False
    assert fit(p).poles == 0 and sign.pole == 0.0


def test_pole_not_found_or_too_deep(tmp_path):
    p = ground_project(tmp_path)
    sign = p.signs[0]
    sign.x = 8.0                                              # 단면 밖
    r = fit(p)
    assert r.poles_failed == 1 and sign.fit_failed and sign.pole == 0.0 and '⚠ 기둥 그대로 1개' in str(r)
    sign.x, sign.y = None, 3.0
    fit(p)
    assert sign.fit_failed and '3.7m' in sign.fit_note
    p.signs = [Sign('거리표', station=1110, label_station=1110, point='m표', structure='교량')]
    r = fit(p)
    assert (r.poles, r.poles_failed, p.signs[0].pole) == (0, 0, 0.0)      # 교량은 토공 바닥 맞춤 대상이 아니다


def test_pole_double_track_uses_deeper_side(tmp_path):
    p = ground_project(tmp_path, [(-6.0, -0.7), (6.0, -0.7), (6.5, -1.0), (12.0, -1.0)], track_mode='double',
                       track_distance=4.3, track_direction={'main': -1, 'sub': 1}, track_index={'main': 0, 'sub': 1})
    fit(p)
    assert p.signs[0].pole == pytest.approx(1.0)


def test_pole_ignores_tunnel_section_at_boundary(route):  # noqa: F811
    p = Project()
    p.inputs.route_path = route
    p.settings.alignment_type, p.settings.offset = '준고속철도', dict(DEFAULT_OFFSET)
    p.signs = [Sign('거리표', station=1110, label_station=1110, point='km표')]
    r = fit(p)
    assert r.poles_borrowed == 1 and p.signs[0].pole == pytest.approx(0.7) and '1099.5' in p.signs[0].fit_note


@pytest.mark.parametrize('kind', ['거리표', '곡선표', '기울기표'])
def test_export_writes_extended_pole(tmp_path, monkeypatch, fallback_font, kind):
    """세 종류 모두 내보낸 CSV 의 기둥이 바닥까지 내려간다"""
    import dataclasses
    from pathlib import Path
    from infrastructure.csvmesh import parse_csv_mesh
    from project.service import DEFAULT_PATHS, ProjectService
    fixtures = Path(__file__).parent / 'fixtures' / 'yongmun_hongcheon'
    p = ground_project(tmp_path)
    p.inputs.alignment_path = str(fixtures / 'bve_alignment.txt')
    p.settings.target_directory = str(tmp_path / 'Object' / 'post')
    (tmp_path / 'Object' / 'post').mkdir(parents=True)
    service = ProjectService(p, lambda m: None, {
        k: dataclasses.replace(v, work_directory=str(tmp_path / 'work' / k)) for k, v in DEFAULT_PATHS.items()})
    p.signs = [service.sign_factory().make(kind, 65000, structure='토공')]
    service.export()
    out = next((tmp_path / 'Object' / 'post').rglob(f'{p.signs[0].name}.csv'))
    parts = parse_csv_mesh(out.read_text(encoding='utf-8').splitlines())
    assert min(_ys(parts, POLE)) == pytest.approx(-0.7, abs=1e-3)


# ── 교량 ─────────────────────────────────────────────────────
# 왼쪽 턱 3.0~3.2, 오른쪽 턱 2.5~2.7 (윗면 0.03), 상판 -0.6, 거더, 상판보다 넓은 교각 코핑
DECK = [(-3.2, -0.9), (-3.2, 0.03), (-3.0, 0.03), (-2.9, -0.6), (2.4, -0.6), (2.5, 0.03), (2.7, 0.03), (2.7, -0.9)]
COPING = [(-4.0, -3.0), (4.0, -3.0)]
RAIL = [(-3.14, 1.0), (-3.06, 1.0), (-3.06, 1.08), (-3.14, 1.08)]
RAIL_POST = [(-3.13, 0.04), (-3.13, 1.2), (-3.07, 1.2), (-3.07, 0.04)]
FLAT = [(-4.5, -0.6), (4.5, -0.6)]


def bridge_project(tmp_path, *shapes, **settings):
    p = make(tmp_path, *[_extrude(s) for s in shapes], **settings)
    p.inputs.section_paths = {'교량': p.inputs.section_paths['터널']}
    p.signs = [Sign('거리표', station=1110, label_station=1110, point='m표', structure='교량')]
    return p


def test_bridge_stands_on_parapet(tmp_path):
    p = bridge_project(tmp_path, DECK, COPING, RAIL, RAIL_POST)
    r = fit(p)
    sign = p.signs[0]
    assert (r.bridges, r.bridges_failed) == (1, 0)
    assert sign.offset(p.settings.offset) == (sign.fit['main'], 0.0)
    radius = pole_radius(sign, '준고속철도')
    assert 0.03 <= radius < 0.035 and sign.fit['main'] + radius == pytest.approx(3.06 - 0.005, abs=0.001)
    assert sign.pole == pytest.approx(-0.03)
    p.settings.track_direction = {'main': 1, 'sub': None}
    fit(p)
    assert sign.fit['main'] == pytest.approx(2.6)             # 오른쪽은 난간이 없어 턱 가운데
    p.settings.bridge_fit = False
    assert fit(p).bridges == 0 and sign.fit == {} and sign.pole == 0.0


def test_bridge_without_parapet_or_typed_x(tmp_path):
    p = bridge_project(tmp_path, FLAT, COPING)
    sign = p.signs[0]
    fit(p)
    assert sign.fit == {} and not sign.fit_failed and sign.pole == pytest.approx(0.6)    # 기본 x 의 상판까지
    p = bridge_project(tmp_path, DECK, RAIL)
    sign = p.signs[0]
    sign.x = 2.0
    fit(p)
    assert sign.offset(p.settings.offset)[0] == 2.0 and sign.pole == pytest.approx(0.6)
    sign.x = 5.0                                              # 교량 밖
    assert fit(p).bridges_failed == 1 and sign.fit_failed


def test_bridge_high_barrier_needs_y(tmp_path):
    high = [(x, 0.9 if y == 0.03 else y) for x, y in DECK]
    p = bridge_project(tmp_path, high)
    sign = p.signs[0]
    assert fit(p).bridges_failed == 1 and '0.90' in sign.fit_note
    assert sign.offset(p.settings.offset) == DEFAULT_OFFSET['교량']
    sign.y = 0.9
    fit(p)
    assert sign.fit['main'] == pytest.approx(3.1) and sign.pole == 0.0


def test_bridge_double_track(tmp_path):
    wide = [(x + 4.3 if x > 0 else x, y) for x, y in DECK]
    p = bridge_project(tmp_path, wide, track_mode='double', track_distance=4.3,
                       track_direction={'main': -1, 'sub': 1}, track_index={'main': 0, 'sub': 1})
    fit(p)
    assert p.signs[0].fit == {'main': pytest.approx(3.1), 'sub': pytest.approx(2.6)}


def test_bridge_skips_tunnel_section(route):  # noqa: F811
    p = Project()
    p.inputs.route_path = route
    p.settings.alignment_type, p.settings.offset = '준고속철도', dict(DEFAULT_OFFSET)
    p.signs = [Sign('거리표', station=1150, label_station=1150, point='m표', structure='교량')]
    r = fit(p)
    assert r.bridges_failed == 1 and p.signs[0].fit == {}


def test_ground_pole_does_not_borrow_bridge(tmp_path):
    """자기 자리에 토공 단면이 없을 때 옆 블록의 교량 턱을 바닥으로 보지 않는다"""
    (tmp_path / 'Object').mkdir()
    (tmp_path / 'Object' / 'b.csv').write_text(_extrude([(-4.0, 0.03), (-3.2, 0.03), (-3.1, -0.6), (3.1, -0.6),
                                                         (3.2, 0.03), (4.0, 0.03)]), encoding='utf-8')
    (tmp_path / 'Object' / 'g.csv').write_text(_extrude(GROUND), encoding='utf-8')
    path = tmp_path / 'route.csv'
    text = '.WallL(1) b.csv\n.DikeL(1) g.csv\n1000,.wall 0;-1;1\n1100,.wallend 0'
    path.write_text(text, encoding='utf-8')
    p = Project()
    p.inputs.route_path = str(path)
    p.settings.alignment_type, p.settings.offset = '준고속철도', dict(DEFAULT_OFFSET)
    p.signs = [Sign('거리표', station=1110, label_station=1110, point='km표')]
    assert fit(p).poles_failed == 1 and p.signs[0].pole == 0.0
    path.write_text(text + '\n1125,.dike 0;-1;1', encoding='utf-8')          # 반대쪽 옆 블록의 토공을 쓴다
    assert fit(p).poles_borrowed == 1 and p.signs[0].pole == pytest.approx(0.7)


def test_embankment_shoulder_is_not_parapet(tmp_path):
    """노반 어깨의 좁은 조각(안쪽이 더 높음)은 턱이 아니다"""
    from project.structures import parapet
    p = bridge_project(tmp_path, [(-6.0, -3.0), (-4.0, -0.7), (-3.6, -0.7), (0.0, -0.6), (4.0, -0.7), (6.0, -3.0)])
    deck = StructureSections.from_project(p).deck_at(1110, '교량')
    assert parapet(deck, -1) is None and parapet(deck, 1) is None


def test_bridge_railing_at_inner_edge(tmp_path):
    """난간이 턱 안쪽에 붙어 자리가 없으면 턱 안쪽 끝에 세운다"""
    p = bridge_project(tmp_path, DECK, [(x + 0.05, y) for x, y in RAIL])
    fit(p)
    assert p.signs[0].fit['main'] == pytest.approx(3.0)


# 턱 안쪽 면이 수직이고 배수구 판(2.3~3.0, 윗면 -0.27)이 붙어 있다 (psc빔 단선 왼쪽과 같은 모양)
DRAIN = [(-3.2, -0.9), (-3.2, 0.03), (-3.0, 0.03), (-3.0, -0.27), (-2.3, -0.27), (-2.3, -0.6), (2.4, -0.6),
         (2.5, 0.03), (2.7, 0.03), (2.7, -0.9)]


def test_bridge_stands_on_drain_plate(tmp_path):
    p = bridge_project(tmp_path, DRAIN, RAIL)
    sign = p.signs[0]
    fit(p)
    radius = pole_radius(sign, '준고속철도')
    assert sign.fit['main'] == pytest.approx(3.0 - radius - 0.005, abs=0.001)
    assert sign.pole == pytest.approx(0.27) and '안쪽 판' in sign.fit_note
    p.settings.track_direction = {'main': 1, 'sub': None}     # 오른쪽은 비스듬한 턱이라 판이 없다
    fit(p)
    assert sign.fit['main'] == pytest.approx(2.6) and sign.pole == pytest.approx(-0.03)


def test_bridge_foundation_clears_curb(tmp_path):
    """기초가 있는 템플릿(고속 곡선표 0.4m)은 기초가 턱을 파고들지 않는다. 판이 좁으면 턱 위에"""
    p = bridge_project(tmp_path, DRAIN)
    p.settings.alignment_type = '고속철도'
    p.signs = [sign := Sign('곡선표', station=1110, label_station=1110, point='SP', structure='교량')]
    fit(p)
    assert sign.fit['main'] == pytest.approx(2.795, abs=0.005) and sign.pole == pytest.approx(0.27)
    narrow = [(-2.8 if x == -2.3 else x, y) for x, y in DRAIN]
    p = bridge_project(tmp_path, narrow, alignment_type='고속철도')
    p.signs = [sign]
    fit(p)
    assert sign.fit['main'] == pytest.approx(3.1)


def test_clear_position():
    from project.fitting import clear_position
    assert clear_position([5.0, -4.3], 3.3) == (2.5, '선로 사이로')
    assert clear_position([1.3, 7.4], 3.3) == (4.35, '선로 사이로')             # 막 갈라진 분기 레일 바깥
    assert clear_position([3.2], 3.3) == (6.5, '옆 선로 바깥쪽으로')
    assert clear_position([3.2, 6.4], 3.3) is None                               # 선로를 둘 건너야 한다


def _siding(tmp_path, siding, ground=(-12.0, 12.0)):
    (tmp_path / 'Object').mkdir(exist_ok=True)
    (tmp_path / 'Object' / 'G.csv').write_text(_extrude([(ground[0], -0.7), (ground[1], -0.7)]), encoding='utf-8')
    route = tmp_path / 'route.csv'
    route.write_text(f'.dikeL(1) G.csv\n0,.dike 0;-1;1\n0,.rail 5;{siding}', encoding='utf-8')
    p = Project()
    p.inputs.route_path = str(route)
    p.settings.alignment_type, p.settings.offset = '준고속철도', dict(DEFAULT_OFFSET)
    p.signs = [Sign('거리표', station=110, label_station=110, point='km표')]
    return p, p.signs[0]


def test_sign_moves_away_from_siding(tmp_path):
    p, sign = _siding(tmp_path, -5.0)
    r = fit(p)
    assert (r.rails, r.rails_failed) == (1, 0) and '옆 선로 피하기 1개' in str(r)
    assert sign.fit == {'main': 2.5} and sign.x is None and '가운데' not in sign.fit_note
    assert sign.pole == pytest.approx(0.7) and not sign.rail_failed
    p, sign = _siding(tmp_path, -3.2)
    fit(p)
    assert sign.fit == {'main': 6.5} and '바깥쪽' in sign.rail_note
    p, sign = _siding(tmp_path, -6.0)                       # 충분히 떨어져 있으면 그대로
    assert fit(p).rails == 0 and sign.fit == {} and sign.rail_note == ''


def test_siding_without_room_warns(tmp_path):
    p, sign = _siding(tmp_path, -3.2, ground=(-5.0, 12.0))  # 대피선 바깥에 노반이 없다
    r = fit(p)
    assert (r.rails, r.rails_failed) == (0, 1)
    assert sign.fit == {} and sign.rail_failed and '평평하지' in sign.rail_note
    p, sign = _siding(tmp_path, -5.0)
    sign.x = 3.3                                            # 직접 넣은 x 는 옮기지 않고 알리기만 한다
    assert fit(p).rails_failed == 1 and sign.offset(p.settings.offset)[0] == 3.3
    sign.x = 2.5
    assert fit(p).rails_failed == 0
    sign.x, p.settings.rail_fit = None, False
    r = fit(p)
    assert (r.rails, r.rails_failed) == (0, 1) and sign.fit == {}


def test_double_track_moves_each_side(tmp_path):
    p, sign = _siding(tmp_path, -5.0)
    p.settings.track_mode, p.settings.track_distance = 'double', 4.3
    p.settings.track_direction, p.settings.track_index = {'main': -1, 'sub': 1}, {'main': 0, 'sub': 1}
    fit(p)
    assert sign.fit == {'main': 2.5}
    assert sign.offset(p.settings.offset, 'sub')[0] == p.settings.offset['토공'][0]


def test_table_marks_rail_state(tmp_path):
    pytest.importorskip('PySide6')
    from qtui.sign_model import Column, SignTableModel
    p, sign = _siding(tmp_path, -3.2, ground=(-5.0, 12.0))
    fit(p)
    assert SignTableModel._fit_state(sign, Column.X) == (sign.rail_note, True)
    assert SignTableModel._fit_state(sign, Column.Y) == (sign.fit_note, False)


def test_helper_rails_are_not_tracks(tmp_path):
    p, sign = _siding(tmp_path, '-5.0;0;7')
    route = tmp_path / 'route.csv'
    text = route.read_text(encoding='utf-8')
    for name, moved in ((r'경부선\궤도\신선.csv', 1), (r'중앙선\노반\토공\사면좌.csv', 0), (r'장항선\궤도\터널레일.csv', 1),
                        (r'철도\통신\트로프L.csv', 0), (r'처음\보는것.csv', 1)):
        route.write_text(f'.Rail(7) {name}\n{text}', encoding='utf-8')
        assert fit(p).rails == moved, name
    # null 은 앞의 종류를 따른다
    for name, moved in ((r'경부선\궤도\신선.csv', 1), (r'중앙선\토공\사면좌.csv', 0)):
        route.write_text(f'.Rail(7) {name}\n.Rail(4) 경부선\\궤도\\null.CSV\n{text}\n100,.railtype 5;4', encoding='utf-8')
        assert fit(p).rails == moved, name


def test_siding_at_other_level_or_unknown_ground(tmp_path):
    p, sign = _siding(tmp_path, '-3.2;-6.0')                # 아래로 지나가는 선로
    assert (fit(p).rails, sign.rail_failed) == (0, False)
    p, sign = _siding(tmp_path, -3.2)
    (tmp_path / 'Object' / 'G.csv').unlink()                # 바깥쪽에 땅이 있는지 모르면 옮기지 않는다
    fit(p)
    assert sign.fit == {} and sign.rail_failed and '읽지 못해' in sign.rail_note


def test_tunnel_does_not_fit_to_cut_slope(tmp_path):
    p = make(tmp_path, _extrude([(-9.0, 6.0), (-5.0, -0.7), (5.0, -0.7), (9.0, 6.0)]))
    p.signs = [sign := Sign('거리표', station=110, label_station=110, point='km표', structure='터널')]
    fit(p)
    assert sign.fit == {} and sign.fit_failed


def _box(near, far, order):
    """승강장 오브젝트: 윗면 (바깥 가장자리 near, 안쪽 far) 네 꼭짓점 — OpenBVE 가 늘이는 순서"""
    points = [(near, 0), (near, 25), (far, 25), (far, 0)]
    return 'CreateMeshBuilder,\n' + '\n'.join(f'AddVertex, {x}, 0.5, {z},' for x, z in points) + f'\nAddFace, {order},\n'


def _platform(tmp_path, form, rail=-10.0):
    p, sign = _siding(tmp_path, rail)
    for name, near, far in (('FormL', -1.7, -2.6), ('FormR', 1.7, 2.6), ('FormCL', -7.2, -2.6), ('FormCR', 7.2, 2.6)):
        (tmp_path / 'Object' / f'{name}.csv').write_text(_box(near, far, '0, 1, 2, 3'), encoding='utf-8')
    route = tmp_path / 'route.csv'
    route.write_text('\n'.join(f'.{n}(7) {n}.csv,,;메모' for n in ('FormL', 'FormR', 'FormCL', 'FormCR'))
                     + f'\n{route.read_text(encoding="utf-8")}\n100,.form {form};0;7;', encoding='utf-8')
    return p, sign


def test_platform_shape(tmp_path):
    from project.structures import StructureSections
    p, _ = _platform(tmp_path, '0;5')
    s = StructureSections.from_project(p)
    tops = {x: s.platform_at(110, x) for x in (-1.6, -1.8, -5.0, -8.2, -8.4, 2.0)}      # 두 선로 사이를 채운다
    assert tops == {-1.6: None, -1.8: 0.5, -5.0: 0.5, -8.2: 0.5, -8.4: None, 2.0: None}
    assert s.platform_at(130, -5.0) is None                                              # 적은 블록에만
    p, _ = _platform(tmp_path, '5;L')
    s = StructureSections.from_project(p)
    assert (s.platform_at(110, -17.0), s.platform_at(110, -17.4), s.platform_at(110, -9.0)) == (0.5, None, None)
    (tmp_path / 'Object' / 'FormCL.csv').unlink()
    s = StructureSections.from_project(p)
    assert s.missing_at(110, scene=True) == ['FormCL.csv'] and s.missing_at(110) == []


def test_sign_stands_on_platform(tmp_path):
    from infrastructure.csvmesh import template_mesh
    p, sign = _platform(tmp_path, '0;5')
    r = fit(p)
    assert r.platforms == 1 and '승강장 바닥 맞춤 1개' in str(r) and not sign.fit_failed
    assert sign.platform == 0.5 and '묻음' in sign.fit_note
    parts = template_mesh(sign.kind, '준고속철도', sign.template, sign.pole)
    before = template_mesh(sign.kind, '준고속철도', sign.template)
    assert max(v[1] for q in parts for v in q.vertices) == max(v[1] for q in before for v in q.vertices)   # 판 높이는 그대로
    foundation = [q for q in parts if max(v[1] for v in q.vertices) < 1.0]
    assert foundation and all(v[1] < 0.5 for q in foundation for v in q.vertices)
    p.settings.pole_fit = False
    assert fit(p).platforms == 0 and sign.platform is None and sign.pole == 0


def test_platform_needs_both_tracks(tmp_path):
    p, sign = _platform(tmp_path, '0;5')
    p.settings.track_mode, p.settings.track_distance = 'double', 4.3
    p.settings.track_direction, p.settings.track_index = {'main': -1, 'sub': 1}, {'main': 0, 'sub': 1}
    assert fit(p).platforms == 0 and sign.pole == pytest.approx(0.7)       # 상선 쪽은 노반이라 깊은 쪽에 맞춘다


def test_moved_sign_and_platform_edge(tmp_path):
    p, sign = _platform(tmp_path, '5;L', rail=-3.2)        # 대피선 바깥쪽이 승강장: 그 위에 선다
    fit(p)
    assert sign.fit == {'main': 6.5} and sign.platform == 0.5


def test_sub_track_follows_route_spacing(tmp_path):
    """상선 간격이 구간마다 달라지면 그 측점의 .rail 위치로 맞춘다"""
    from project.geometry import TrackGeometry
    from project.structures import StructureSections
    (tmp_path / 'Object').mkdir()
    (tmp_path / 'Object' / 'T.csv').write_text(_extrude([(-3.0, 0.0), (-3.0, 6.0), (7.6, 6.0), (7.6, 0.0)]), encoding='utf-8')
    (tmp_path / 'Object' / 'P.csv').write_text(_extrude([(-1.0, -9.0), (1.0, -9.0)]), encoding='utf-8')
    route = tmp_path / 'route.csv'
    route.write_text('.WallL(1) T.csv\n.WallR(2) P.csv\n0,.wall 0;-1;1,.wall 1;1;2,.rail 1;4.5\n'
                     '100,.rail 1;4.5\n125,.rail 1;4.9\n200,.railend 1;4.9', encoding='utf-8')
    p = Project()
    p.inputs.route_path = str(route)
    st = p.settings
    st.alignment_type, st.offset = '준고속철도', dict(DEFAULT_OFFSET)
    st.track_mode, st.track_distance = 'double', 4.3
    st.track_direction, st.track_index = {'main': -1, 'sub': 1}, {'main': 0, 'sub': 1}
    p.signs = [tunnel_sign(s) for s in (50, 110, 150, 210)]
    s = StructureSections.from_project(p)
    assert [s.sub_center(g.station) for g in p.signs] == [4.5, pytest.approx(4.66), 4.9, None]
    fit(p)
    # 상선 표지판의 절대 위치는 벽을 따라 그대로, 자기 선로에서 잰 x 만 달라진다
    at = [g.fit['sub'] + c for g, c in zip(p.signs, (4.5, 4.66, 4.9, 4.3))]
    assert at == [pytest.approx(at[0], abs=0.002)] * 4
    assert len({g.fit['main'] for g in p.signs}) == 1
    plate = [q[0] for a in s.section_at(110, '터널') for q in a[:2] if q[1] == -9.0]
    assert (min(plate), max(plate)) == (pytest.approx(3.66), pytest.approx(5.66))     # 상선 오브젝트도 따라간다
    g = TrackGeometry.from_path(os.path.join(os.path.dirname(__file__), 'fixtures/yongmun_hongcheon/bve_alignment.txt'))
    main, sub = g.placements(p.signs[1], st, s.sub_center(110))
    assert ((main.frame.x - sub.frame.x) ** 2 + (main.frame.y - sub.frame.y) ** 2) ** 0.5 == pytest.approx(4.66)


# 확폭터널: 대피선 레일에 놓이고 천장이 본선 쪽으로 길게 뻗은 반쪽 단면
WIDE_LEFT = [(-3.5, -0.5), (-3.5, 6.0), (20.0, 6.0)]
WIDE_RIGHT = [(3.5, -0.5), (3.5, 6.0), (-20.0, 6.0)]


def _widened(tmp_path, left, right, extra=''):
    (tmp_path / 'Object').mkdir(exist_ok=True)
    for name, shape in (('L', WIDE_LEFT), ('R', WIDE_RIGHT), ('N', DOUBLE)):
        (tmp_path / 'Object' / f'{name}.csv').write_text(_extrude(shape), encoding='utf-8')
    route = tmp_path / 'route.csv'
    route.write_text('.WallL(1) L.csv\n.WallR(1) R.csv\n.WallL(2) N.csv\n'
                     f'0,.rail 1;4.3,.rail 2;{left},.rail 3;{right},.wall 0;-1;2\n'
                     f'100,.wallend 0,.wall 2;-1;1,.wall 3;1;1{extra}', encoding='utf-8')
    p = Project()
    p.inputs.route_path = str(route)
    st = p.settings
    st.alignment_type, st.offset = '준고속철도', dict(DEFAULT_OFFSET)
    st.track_mode, st.track_distance = 'double', 4.3
    st.track_direction, st.track_index = {'main': -1, 'sub': 1}, {'main': 0, 'sub': 1}
    return p


def test_widened_tunnel_uses_siding_wall(tmp_path):
    p = _widened(tmp_path, -2.7, 7.0)
    p.signs = [tunnel_sign(50), tunnel_sign(110), tunnel_sign(110, x=3.0)]
    r = fit(p)
    assert (r.fitted, r.widened, r.far, r.failed) == (2, 1, 0, 0) and '확폭 터널 바깥벽 1개' in str(r)
    assert p.signs[0].fit['main'] == pytest.approx(3.5, abs=0.002)          # 자기 터널이 있으면 그 벽
    assert p.signs[1].fit == {'main': pytest.approx(6.2, abs=0.002), 'sub': pytest.approx(6.2, abs=0.002)}  # 옆 블록보다 먼저
    assert not p.signs[1].rail_failed and p.signs[2].fit == {}


def test_widened_tunnel_far_wall_is_marked(tmp_path):
    p = _widened(tmp_path, -6.0, 7.0)
    p.signs = [tunnel_sign(110)]
    assert fit(p).far == 1
    (sign,) = p.signs
    assert sign.fit['main'] == pytest.approx(9.5, abs=0.002) and sign.fit_far and not sign.fit_failed
    assert '멂' in sign.fit_note


def test_widened_tunnel_needs_siding_and_roof(tmp_path):
    # 본선 위를 덮지 않는 옆 터널(따로 뚫린 단선터널)에는 붙이지 않는다
    p = _widened(tmp_path, -30.0, 34.3)
    p.signs = [tunnel_sign(210)]
    assert fit(p).failed == 1 and p.signs[0].fit == {}
    # 옆 선로 없이 먼 벽은 예전처럼 믿지 않는다
    p = _widened(tmp_path, -6.0, 7.0, ',.railend 2')
    p.signs = [tunnel_sign(210)]
    assert fit(p).widened == 0
