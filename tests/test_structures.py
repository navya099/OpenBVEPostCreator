"""구조물 단면: route.csv 의 .wall/.dike 를 따라가 측점별 오브젝트를 찾고 자른다 (가상 노선)"""
import os
from pathlib import Path

import pytest

from project.project import Project
from project.structures import (RouteStructures, StructureSections, find_object_root, floor_height, read_text,
                                wall_distance)

FIX = Path(__file__).parent / 'fixtures' / 'yongmun_hongcheon'


def _extrude(points, texture='concrete.jpg'):
    """(x, y) 꺾은선을 z 0~25 로 뽑은 오브젝트 CSV"""
    lines = ['CreateMeshBuilder,']
    lines += [f'AddVertex, {x}, {y}, {z},' for x, y in points for z in (0, 25)]
    lines += [f'AddFace, {2 * i}, {2 * i + 1}, {2 * i + 3}, {2 * i + 2},' for i in range(len(points) - 1)]
    return '\n'.join(lines + [f'LoadTexture, {texture},'])


TUNNEL = [(-2.6, 0.0), (-3.0, 4.0), (3.4, 4.0), (3.0, 0.0)]      # 벽이 기운 비대칭 단선 터널
GROUND = [(-6.0, -3.0), (-4.0, -0.7), (4.0, -0.7), (6.0, -3.0)]


@pytest.fixture
def route(tmp_path):
    """Railway/Route/노선/route.csv + Railway/Object/…"""
    objects, folder = tmp_path / 'Railway' / 'Object', tmp_path / 'Railway' / 'Route' / '노선'
    (objects / '터널').mkdir(parents=True)
    (folder / '구간').mkdir(parents=True)
    (objects / '터널' / 'natm.csv').write_text(_extrude(TUNNEL), encoding='utf-8')
    (objects / '토공.csv').write_text(_extrude(GROUND, 'grass.jpg'), encoding='utf-8')
    (folder / '목록.txt').write_text('.WallL(5) 터널\\natm.csv,,;\n.Wallr(5) null.csv,,;\n.dikeL(2) 토공.csv,;설명\n'
                                     '.dikeR(2) null.csv\n.WallL(6) 없는것.csv\n.WallR(6) 터널\\natm.csv\n',
                                     encoding='cp949')
    (folder / '구간' / '구조물.txt').write_text(
        '0\n.dike 0;-1;2;,.dike 1;-1;9\n,;T1\n110\n.wall 0;-1;5;\n.dikeend 0;\n.freeobj 0;60;\n'
        '200\n.wallend 0;\n.dike 0;-1;2;\n300,.wall 1;0;5\n350,.wall 0;-1;6\n', encoding='utf-8')
    path = folder / 'route.csv'
    path.write_text('With Structure\n$Include(목록.txt)\nWith Track\n$Include(구간\\구조물.txt:1000)\n$Include(없음.txt)\n',
                    encoding='utf-8')
    return str(path)


def test_route_structures_by_station(route):
    r = RouteStructures.load(route)
    assert [os.path.basename(p) for p in r.missing] == ['없음.txt']
    assert r.paths_at(1050) == ['토공.csv']
    assert r.paths_at(1099.9) == ['토공.csv']
    assert r.paths_at(1100) == ['터널\\natm.csv']         # 1110 의 명령은 그 블록 시작(1100)부터
    assert r.paths_at(1199) == ['터널\\natm.csv']
    assert r.paths_at(1200) == ['토공.csv']
    assert r.paths_at(1310) == ['토공.csv']               # 레일 1 의 벽은 무시
    assert r.paths_at(1360) == ['없는것.csv', '토공.csv']   # 방향 -1 은 왼쪽 오브젝트만
    assert r.paths_at(990) == []


def test_sections_and_clearance(route, tmp_path):
    s = StructureSections(route)
    assert s.object_root == str(tmp_path / 'Railway' / 'Object')
    for station in (1100, 1112.5, 1124.99):               # 블록 끝면과 겹쳐도 잘린다
        section = s.section_at(station, '터널')
        assert len(section) == 6                          # 면 3개 × 삼각형 2
        assert wall_distance(section, -1, 2.0) == pytest.approx(2.8)
        assert wall_distance(section, 1, 2.0) == pytest.approx(3.2)
        assert wall_distance(section, 1, 9.0) is None
    ground = s.section_at(1050, '토공')
    assert floor_height(ground, -3.3, 0.3) == pytest.approx(-0.7)
    assert floor_height(ground, -9.0, 0.3) is None
    assert s.missing_at(1360) == ['없는것.csv']


def test_sub_track_rail_objects(tmp_path):
    """복선 노반을 레일 0 왼쪽·레일 1 오른쪽으로 나눠 깐 노선: 부본선 레일의 오브젝트도 중심 간격만큼 옮겨 읽는다"""
    from project.project import Project
    objects = tmp_path / 'Object'
    objects.mkdir()
    (objects / 'L.csv').write_text(_extrude([(-6.0, -3.0), (-4.0, -0.7), (2.15, -0.7)]), encoding='utf-8')
    (objects / 'R.csv').write_text(_extrude([(-2.15, -0.7), (4.0, -0.9), (6.0, -3.0)]), encoding='utf-8')
    route = tmp_path / 'route.csv'
    route.write_text('.dikeL(10) L.csv\n.dikeR(10) R.csv\n.dikeR(11) 없음.csv\n'
                     '0,.dike 0;-1;10;,.dike 1;1;10;\n100,.dike 1;1;11\n200,.dikeend 1;', encoding='utf-8')
    p = Project()
    p.inputs.route_path = str(route)
    single = StructureSections.from_project(p)
    assert [os.path.basename(n) for n in single.paths_at(50, '토공')] == ['L.csv'] and single.missing_at(100) == []

    p.settings.track_mode, p.settings.track_distance = 'double', 4.3
    p.settings.track_direction, p.settings.track_index = {'main': -1, 'sub': 1}, {'main': 0, 'sub': 1}
    s = StructureSections.from_project(p)
    assert [os.path.basename(n) for n in s.paths_at(50, '토공')] == ['L.csv', 'R.csv']
    section = s.section_at(50, '토공')
    assert floor_height(section, -3.3, 0.3) == pytest.approx(-0.7)
    assert floor_height(section, 4.3 + 4.0, 0.3) == pytest.approx(-0.9)
    assert s.missing_at(100) == ['없음.csv'] and s.missing_at(200) == []
    assert floor_height(s.section_at(200, '토공'), 4.3 + 4.0, 0.3) is None

    p.settings.track_direction = {'main': 1, 'sub': -1}          # 부본선이 왼쪽이면 -4.3 에
    assert floor_height(StructureSections.from_project(p).section_at(50, '토공'), -4.3 + 4.0, 0.3) is not None
    assert StructureSections.from_project(p).tracks == [(0, 0.0), (1, -4.3)]


def test_fallback_to_section_paths(route, tmp_path):
    natm = str(tmp_path / 'Railway' / 'Object' / '터널' / 'natm.csv')
    s = StructureSections('', {'터널': natm})
    assert s.section_at(500, '터널') and not s.section_at(500, '토공')
    s = StructureSections(route, {'토공': natm, '교량': '없는파일.csv'})
    assert s.paths_at(500, '토공') == [natm]               # 노선 파일에 구조물이 없는 측점
    assert s.paths_at(500, '교량') == []
    assert s.paths_at(1050, '토공')[0].endswith('토공.csv')   # 노선 파일이 먼저


def test_object_root_from_target_directory(tmp_path):
    route = tmp_path / 'elsewhere' / 'route.csv'
    target = os.path.join(str(tmp_path), 'Railway', 'Object', '노선', 'post')
    assert find_object_root(str(route), target) == os.path.join(str(tmp_path), 'Railway', 'Object')
    assert find_object_root(str(route)) == ''


def test_read_text_encodings(tmp_path):
    for encoding in ('utf-8', 'utf-8-sig', 'cp949'):
        (tmp_path / 'a.txt').write_text('터널', encoding=encoding)
        assert read_text(str(tmp_path / 'a.txt')) == '터널'


def test_project_keeps_section_paths_relative(route, tmp_path):
    p = Project()
    p.inputs.route_path = route
    p.inputs.section_paths = {'터널': str(tmp_path / 'Railway' / 'Object' / '터널' / 'natm.csv')}
    path = p.save(str(tmp_path / 'p.bvepost'))
    text = Path(path).read_text(encoding='utf-8')
    assert str(tmp_path) not in text and 'Railway/Object/터널/natm.csv' in text
    assert Project.load(path).inputs == p.inputs


def test_views_show_structure(route, request):
    pytest.importorskip('PySide6')
    pytest.importorskip('pyqtgraph')
    pytest.importorskip('pytestqt')
    qtbot = request.getfixturevalue('qtbot')
    from model.sign import Sign
    from project.project import DEFAULT_OFFSET
    from qtui.input_panel import InputPanel
    from qtui.viewports import ViewportPanel
    p = Project()
    p.inputs.alignment_path = str(FIX / 'bve_alignment.txt')
    p.inputs.route_path = route
    p.settings.alignment_type, p.settings.offset = '준고속철도', dict(DEFAULT_OFFSET)
    p.signs = [Sign('거리표', station=1110, label_station=1110, point='km표', structure='터널'),
               Sign('거리표', station=1050, label_station=1050, point='km표'),
               Sign('거리표', station=1360, label_station=1360, point='km표', structure='교량')]
    view = ViewportPanel(p)
    qtbot.addWidget(view)
    view.set_selection([p.signs[0].id])
    text = view.section.info.text()
    assert '벽 x -2.80' in text and '벽 속 1.75m' in text and 'natm.csv' in text
    p.signs[0].x = 2.8                                    # 벽에 맞추면 표시가 바뀐다
    view.update_signs()
    assert '벽에 맞음' in view.section.info.text()
    view.set_selection([p.signs[1].id])
    assert '바닥에서 0.70m 떠 있음' in view.section.info.text()
    view.set_selection([p.signs[2].id])
    lines = view.section.info.text().split('\n')
    assert '없는것.csv' not in next(t for t in lines if t.startswith('단면:'))
    assert any('읽지 못함' in t and '없는것.csv' in t for t in lines)          # 일부만 못 읽어도 알린다

    panel = InputPanel(p)
    qtbot.addWidget(panel)
    assert '구간 4개' in panel.section_info.text() and 'Object' in panel.section_info.text()
    p.inputs.section_paths['교량'] = '없음.csv'
    panel.refresh()
    assert '파일 없음 — 교량' in panel.section_info.text()
    panel.clear_sections()
    assert p.inputs.section_paths == {}


def test_siding_rails_and_their_structures(tmp_path):
    """대피선: .rail 위치를 블록 안에서 잇고, 그 레일의 노반도 보기·토공 바닥에 넣는다 (터널·교량 맞춤에는 안 쓴다)"""
    objects = tmp_path / 'Object'
    objects.mkdir()
    (objects / 'G.csv').write_text(_extrude([(-4.0, -0.7), (4.0, -0.7)]), encoding='utf-8')
    (objects / 'S.csv').write_text(_extrude([(-3.0, -0.6), (3.0, -0.6)]), encoding='utf-8')
    route = tmp_path / 'route.csv'
    route.write_text('.dikeL(1) G.csv\n.dikeL(2) S.csv\n.dikeL(3) 없음.csv\n0,.dike 0;-1;1,.railtype 5;1\n'
                     '100,.rail 5;0;0;0,.rail 7;300\n125,.rail 5;-2;,.dike 5;-1;2\n150,.rail 5;-6;0.2\n'
                     '200,.dike 5;-1;3\n225,.railend 5;-6.5', encoding='utf-8')
    s = StructureSections(str(route))
    assert s.rail_positions(50) == {} and s.rail_positions(110) == {5: (pytest.approx(-0.8), 0.0)}   # 먼 레일 7 은 뺀다
    assert s.rail_positions(125)[5] == (-2.0, 0.0)
    assert s.rail_positions(137.5)[5] == (pytest.approx(-4.0), pytest.approx(0.1))
    assert s.rail_positions(190)[5] == (-6.0, 0.2) and s.rail_positions(212.5)[5][0] == pytest.approx(-6.25)
    assert s.rail_positions(225) == {}
    assert floor_height(s.section_at(160, '토공'), -7.0, 0.3) is None              # 본선 것만
    assert floor_height(s.scene_at(160, '토공'), -7.0, 0.3) == pytest.approx(-0.4)
    assert floor_height(s.scene_at(137.5, '토공'), -6.5, 0.3) == pytest.approx(-0.5)
    assert [os.path.basename(p) for p in s.scene_paths(160, '토공')] == ['G.csv', 'S.csv']
    assert s.missing_at(210) == [] and s.missing_at(210, scene=True) == ['없음.csv']
    assert [part.vertices[0][0] for part in s.scene_parts(125, '토공')] == [-4.0, -5.0]

    from project.fitting import fit_signs
    from project.project import DEFAULT_OFFSET, Project
    from model.sign import Sign
    p = Project()
    p.inputs.route_path = str(route)
    p.settings.alignment_type, p.settings.offset = '준고속철도', dict(DEFAULT_OFFSET)
    p.signs = [Sign('거리표', station=160, label_station=160, point='km표')]
    fit_signs(p, s)
    assert p.signs[0].pole == pytest.approx(0.4)                                    # 대피선 노반 윗면


def test_section_view_shows_siding(tmp_path, request):
    for name in ('PySide6', 'pyqtgraph', 'pytestqt'):
        pytest.importorskip(name)
    qtbot = request.getfixturevalue('qtbot')
    from model.sign import Sign
    from project.project import DEFAULT_OFFSET
    from qtui.viewports import ViewportPanel
    (tmp_path / 'Object').mkdir()
    (tmp_path / 'Object' / 'G.csv').write_text(_extrude([(-4.0, -0.7), (4.0, -0.7)]), encoding='utf-8')
    route = tmp_path / 'route.csv'
    route.write_text('.dikeL(1) G.csv\n0,.dike 0;-1;1\n100,.rail 5;-3.8\n200,.rail 5;-12\n300,.railend 5;-12', encoding='utf-8')
    p = Project()
    p.inputs.route_path = str(route)
    p.settings.alignment_type, p.settings.offset = '준고속철도', dict(DEFAULT_OFFSET)
    p.signs = [Sign('거리표', station=s, label_station=s, point='km표') for s in (50, 110, 210)]
    view = ViewportPanel(p)
    qtbot.addWidget(view)
    texts = []
    for sign in p.signs:
        view.set_selection([sign.id])
        texts.append(view.section.info.text())
    assert '레일' not in texts[0]
    assert '⚠ 레일 5 중심에서 0.50m' in texts[1]
    assert '레일 5 중심에서 8.70m' in texts[2] and '⚠ 레일' not in texts[2]
    assert view.section.viewRange()[0][0] < -14                                    # 대피선까지 화면에


def test_object_file_problems(tmp_path):
    import shutil
    near, far = tmp_path / 'BVE' / 'Route' / 'Object', tmp_path / 'BVE' / 'Object'
    near.mkdir(parents=True)
    far.mkdir()
    route = tmp_path / 'BVE' / 'Route' / 'route.csv'
    route.write_text('.WallL(1) T.csv\n0,.wall 0;-1;1', encoding='utf-8')
    mesh = _extrude(TUNNEL)
    s = StructureSections(str(route))
    assert s.missing_at(10) == ['T.csv']
    assert '파일이 없음' in s.problem('T.csv') and str(near / 'T.csv') in s.problem('T.csv') and str(far / 'T.csv') in s.problem('T.csv')
    (far / 'T.csv').write_text(mesh, encoding='utf-8')                    # 가까운 Object 에 없으면 위쪽 Object 를 본다
    s = StructureSections(str(route))
    assert s.missing_at(10) == [] and s.problem('T.csv') == '' and s.section_at(10, '터널')
    (far / 'T.csv').write_text(mesh, encoding='utf-16')
    assert StructureSections(str(route)).missing_at(10) == []
    (far / 'T.csv').write_text('CreateMeshBuilder,\nCube,1,1,1,', encoding='utf-8')
    assert '면이 없음' in StructureSections(str(route)).problem('T.csv') and 'Cube' in StructureSections(str(route)).problem('T.csv')
    shutil.rmtree(near)
    shutil.rmtree(far)
    assert 'Object 폴더가 없음' in StructureSections(str(route)).problem('T.csv')


def test_tunnel_laid_as_rail_object(tmp_path):
    """터널을 .wall 이 아니라 본선에 겹친 보조 레일의 레일 종류로 까는 노선 (.rail 30;;;32)"""
    root = tmp_path / 'BVE'
    folder = root / 'Object' / '선' / '노반' / '터널'
    folder.mkdir(parents=True)
    (folder / 'natm.csv').write_text(_extrude(TUNNEL), encoding='utf-8')
    route = tmp_path / '딴곳' / 'route.csv'
    route.parent.mkdir()
    route.write_text('.Rail(0) 선\\궤도\\자갈.csv\n.Rail(32) 선\\노반\\터널\\natm.csv\n.Rail(33) 선\\통신\\트로프.csv\n'
                     '0,.rail 30;;;32,.rail 31;0;0;33\n100,.railend 30;\n200,.rail 30;-12;0;32', encoding='utf-8')
    s = StructureSections(str(route))
    assert s.object_root == '' and 'Object 폴더 지정' in s.problem('x.csv')
    for chosen in (root, root / 'Object'):                       # 위쪽 폴더를 골라도 된다
        s = StructureSections(str(route), object_root=str(chosen))
        assert s.walls_at(50, '터널') and s.missing_at(50, scene=True) == []
    assert len(s.scene_at(50, '터널')) == len(s.section_at(50, '터널'))      # 두 번 그리지 않는다
    assert s.section_at(110, '터널') == []
    assert s.section_at(210, '터널') == [] and s.scene_at(210, '터널')       # 옆 터널은 보기에만

    from model.sign import Sign
    from project.fitting import fit_signs
    from project.project import DEFAULT_OFFSET, Project
    p = Project()
    p.inputs.route_path, p.inputs.object_root = str(route), str(root)
    p.settings.alignment_type, p.settings.offset = '준고속철도', dict(DEFAULT_OFFSET)
    p.signs = [Sign('거리표', station=50, label_station=50, point='km표', structure='터널')]
    assert fit_signs(p, StructureSections.from_project(p)).fitted == 1
    path = tmp_path / 'p.json'
    p.save(str(path))
    assert os.path.samefile(Project.load(p.path or str(path)).inputs.object_root, root)
