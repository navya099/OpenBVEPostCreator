"""뷰포트: 선형 기하(측점 → 좌표·방향, 표지판 설치 위치), 템플릿 메시, 화면 선택 연동"""
import math
import os
from pathlib import Path

import pytest

from common.alignment import AlignmentRow
from infrastructure.csvmesh import bounds, parse_csv_mesh, template_mesh
from model.sign import Sign
from project.geometry import TrackGeometry, structure_spans
from project.project import ProjectSettings

FIX = Path(__file__).parent / 'fixtures' / 'yongmun_hongcheon'
OFFSET = {'토공': (3.0, 0.5), '교량': (2.8, 0.0), '터널': (2.5, 2.0)}


def _straight(bearing=0.0, n=5):
    """방위 bearing 으로 25m 마다, 높이는 1‰ 오르막, 레일이 지면보다 1m 위"""
    c, s = math.cos(bearing), math.sin(bearing)
    return TrackGeometry([AlignmentRow(i * 25.0, c * i * 25, s * i * 25, 10 + 0.025 * i, bearing, 0, 0, 0.001, 1.0)
                          for i in range(n)])


def test_frame_interpolates_and_extends():
    g = _straight()
    f = g.frame(37.5)
    assert (f.x, f.y) == pytest.approx((37.5, 0.0)) and f.z == pytest.approx(10.0375)
    assert f.ground == pytest.approx(f.z - 1.0)
    assert g.frame(-10).x == pytest.approx(-10.0)          # 앞쪽 연장
    assert g.frame(110).x == pytest.approx(110.0)          # 뒤쪽 연장
    # 오른쪽 = 진행 방향에서 시계 방향 90° (동쪽으로 가면 남쪽)
    assert f.right == pytest.approx((0.0, -1.0))
    assert f.to_world(2.0, 1.0, 0.0) == pytest.approx((37.5, -2.0, f.z + 1.0))


def test_nearest_station():
    g = _straight(math.pi / 2)          # 북쪽(+Y)으로 직선
    f = g.frame(37.5)
    x, y, _ = f.to_world(3.0, 0.0)
    station, dist = g.nearest_station(x, y)
    assert station == pytest.approx(37.5) and dist == pytest.approx(3.0)
    assert g.nearest_station(f.x, f.y - 1000)[0] == g.start        # 범위 밖은 끝 측점


def test_bearing_unwrap():
    rows = [AlignmentRow(0, 0, 0, 0, math.pi - 0.01, 0, 0, 0, 0), AlignmentRow(25, -25, 0, 0, -math.pi + 0.01, 0, 0, 0, 0)]
    f = TrackGeometry(rows).frame(12.5)
    assert abs(abs(f.bearing) - math.pi) < 1e-9        # ±π 경계에서 0 쪽으로 튀지 않는다


def test_placements_follow_freeobj_rules():
    g = _straight(bearing=math.pi / 2)                  # 북쪽으로 진행 → 오른쪽은 동쪽(+X)
    st = ProjectSettings(offset=OFFSET, track_direction={'main': -1, 'sub': None})
    sign = Sign('곡선표', station=50, label_station=50, point='SP', structure='토공')
    (pl,) = g.placements(sign, st)
    assert (pl.x, pl.y, pl.rotation) == (-3.0, 0.5, 0)
    assert pl.world == pytest.approx((-3.0, 50.0, 10.05 + 0.5))      # 왼쪽 = 서쪽
    # 오른쪽 설치는 회전 180: 템플릿 +x(선로 쪽)가 선로 쪽(-x)을 향한다
    st.track_direction = {'main': 1, 'sub': None}
    (pl,) = g.placements(sign, st)
    assert pl.local_to_track(0.5, 1.0, 0.2) == pytest.approx((3.0 - 0.5, 1.5, -0.2))
    # 표지판별 x·y
    sign.x, sign.y = 6.0, None
    assert g.placements(sign, st)[0].x == 6.0
    # 복선: 하선·상선 둘
    st.track_mode, st.track_direction, st.track_distance = 'double', {'main': -1, 'sub': 1}, 4.0
    main, sub = g.placements(sign, st)
    assert (main.track, sub.track) == ('main', 'sub') and sub.x == 6.0 and sub.rotation == 180
    assert sub.frame.x == pytest.approx(4.0)            # 상선 중심은 오른쪽 4m


def test_yongmun_geometry_and_structures():
    g = TrackGeometry.from_path(str(FIX / 'bve_alignment.txt'))
    assert (g.start, g.end) == (59050.0, 91650.0)
    f = g.frame(59062.5)
    assert f.x == pytest.approx((253209.496 + 253231.028) / 2, abs=1e-3)
    assert TrackGeometry.from_path(str(FIX / 'curve_info.txt')) is None    # 좌표 없는 예전 형식
    spans = structure_spans(str(FIX / '구조물.xlsx'), 59057.455)
    assert len(spans['교량']) == 11 and len(spans['터널']) == 14
    assert spans['교량'][0] == pytest.approx((440 + 59057.455, 800 + 59057.455))


def test_parse_csv_mesh_commands():
    parts = parse_csv_mesh([
        'CreateMeshBuilder', 'AddVertex, 0, 0, 0', 'AddVertex, 1, 0, 0', 'AddVertex, 1, 1, 0', 'AddVertex, 0, 1, 0',
        'AddFace, 0, 1, 2, 3', 'SetColor, 10, 20, 30', 'LoadTexture, a.png,', 'Translate, 0, 0, 5 ; 주석',
        'CreateMeshBuilder', 'AddVertex, 0, 0, 0', 'AddVertex, 1, 0, 0', 'AddVertex, 0, 1, 0', 'AddFace, 0, 1, 2',
        'RotateAll, 0, 1, 0, 180', 'AddFace, 0, 1, 9',     # 잘못된 면은 버림
    ])
    assert len(parts) == 2 and parts[0].color == (10, 20, 30, 255) and parts[0].texture == 'a.png'
    assert list(parts[0].triangles()) == [(0, 1, 2), (0, 2, 3)]
    assert parts[0].vertices[1] == pytest.approx((-1.0, 0.0, -5.0))      # Translate 후 RotateAll
    assert len(parts[1].faces) == 1


@pytest.mark.skipif(not os.path.isdir('assets'), reason='assets 없음')
def test_template_meshes():
    b = bounds(template_mesh('곡선표', '준고속철도', 'SP_토공용'))
    assert b[1] == pytest.approx((0.0, 1.88)) and b[0][0] < 0 < b[0][1]     # 기둥 아래 가운데가 원점
    assert template_mesh('곡선표', '일반철도', 'PC_토공용') == []           # 의도적으로 빈 오브젝트
    assert template_mesh('거리표', '일반철도', '없는템플릿') == []


# ── 화면 ──────────────────────────────────────────────────────
@pytest.fixture
def qt(request):
    """Qt 가 없는 환경(시스템 파이썬)에서는 뷰포트 테스트를 건너뛴다."""
    pytest.importorskip('PySide6')
    pytest.importorskip('pyqtgraph')
    pytest.importorskip('pytestqt')
    return request.getfixturevalue('qtbot')


@pytest.fixture
def panel(qt):
    qtbot = qt
    from qtui.viewports import ViewportPanel
    from project.project import Project
    p = Project()
    p.inputs.alignment_path = str(FIX / 'bve_alignment.txt')
    p.inputs.structure_excel_path = str(FIX / '구조물.xlsx')
    p.inputs.structure_station_offset = 59057.455
    p.settings.alignment_type = '준고속철도'
    p.settings.offset = OFFSET
    p.signs = [Sign('곡선표', station=59375, label_station=59375, point='SP'),
               Sign('거리표', station=60000, label_station=60000, point='km표', structure='터널'),
               Sign('기울기표', station=70000, label_station=70000, point='VIP', source='manual')]
    w = ViewportPanel(p)
    qtbot.addWidget(w)
    return w


def test_panel_draws_and_syncs_selection(panel, qt):
    assert panel.count() == 4
    assert len(panel.plan.signs_item.data) == 3 and len(panel.profile.signs_item.data) == 3
    clicked = []
    panel.sign_clicked.connect(clicked.append)
    points = panel.plan.signs_item.points()
    panel.plan.signs_item.sigClicked.emit(panel.plan.signs_item, [points[1]], None)
    assert clicked == [points[1].data()]

    sid = panel.project.signs[0].id
    panel.set_selection([sid])
    assert len(panel.plan.selected_item.data) == 1
    assert panel.section.info.isVisibleTo(panel.section) and 'SP_토공용' in panel.section.info.text()
    # 표지판을 고치면 다시 그린다
    panel.project.signs[0].x = 9.0
    panel.update_signs()
    assert '본선 x -9' in panel.section.info.text()


def test_panel_without_coordinates(qt, panel):
    panel.project.inputs.alignment_path = str(FIX / 'curve_info.txt')
    panel.reload()
    assert '좌표가 없습니다' in panel.plan.message.textItem.toPlainText()
    panel.set_selection([panel.project.signs[0].id])
    assert 'SP_토공용' in panel.section.info.text()          # 횡단은 선로 좌표만으로 그린다


def test_3d_tab_builds_meshes(panel):
    sid = panel.project.signs[0].id
    panel.set_selection([sid])
    panel.setCurrentIndex(3)                      # 처음 열 때 만든다
    v = panel.view3d
    if v.view is None:
        pytest.skip(v.error)
    names = [type(i).__name__ for i in v._items]
    assert names.count('GLLinePlotItem') == 2 and 'GLMeshItem' in names   # 레일 둘 + 표지판 메시


def test_right_click_opens_add_menu(panel, qt, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    shown = []
    view = panel.profile
    monkeypatch.setattr(view, 'show_menu', lambda menu, pos: shown.append([x.text() for x in menu.actions()]))
    panel.setCurrentIndex(1)
    panel.resize(800, 500)
    panel.show()
    qt.waitExposed(panel)
    center = view.mapFromScene(view.getViewBox().sceneBoundingRect().center())
    qt.mouseClick(view.viewport(), Qt.RightButton, pos=QPoint(center.x(), center.y()))
    assert shown and shown[0][0].startswith('여기에 표지판 추가') and shown[0][-1] == '전체 보기'
