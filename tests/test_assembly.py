"""부품 조립식 템플릿 (assets/<제표>/<노선>/assembly.json + parts/)"""
import copy
import math
import os
import re

import pytest

from config import CURVE_PATHS
from infrastructure import assembly, parametric, signrules
from infrastructure.csvmanager import CSVManager

SEMI = os.path.join(CURVE_PATHS.source_root, '준고속철도')
TEMPLATES = [f'{t}_{s}용' for t in ('SP', 'PC', 'CP', 'PS', 'BC', 'EC') for s in ('토공', '교량', '터널')]


def test_semi_high_speed_curve_uses_parts():
    """준고속 곡선표는 통짜 CSV 없이 부품 조립으로만 만든다"""
    assert set(assembly.load_assembly(SEMI)) == set(TEMPLATES)
    assert not [t for t in TEMPLATES if os.path.exists(os.path.join(SEMI, f'{t}.csv'))]


@pytest.mark.parametrize('template', TEMPLATES)
def test_assembled_template(template):
    lines = CSVManager.template_lines(SEMI, template)
    text = ''.join(lines)
    textures = set(re.findall(r'LoadTexture, ([^,]+),', text))
    sign = template.split('_')[0]
    assert f'{sign}.png' in textures                 # 표지면 자리표시 → 주요점 이름
    assert assembly.SIGN_TEXTURE not in textures
    assert '6000.png' not in textures
    for tex in textures - {f'{sign}.png', 'R.png'}:  # 나머지 텍스처는 에셋에 있어야 한다
        assert os.path.exists(os.path.join(SEMI, tex)), tex
    # 반경판은 곡선 시·종점에만
    assert ('R.png' in textures) == (sign in ('SP', 'PS', 'BC', 'EC'))
    assert text.count('CreateMeshBuilder') >= 2


def test_every_part_is_used():
    entries = [e for spec in assembly.load_assembly(SEMI).values() for e in spec['부품']]
    used = {e['부품'] for e in entries if '부품' in e}
    files = {os.path.relpath(os.path.join(d, f), os.path.join(SEMI, assembly.PARTS_DIR))[:-4].replace(os.sep, '/')
             for d, _, fs in os.walk(os.path.join(SEMI, assembly.PARTS_DIR)) for f in fs}
    assert used == files
    assert {u.split('/')[0] for u in used} == {'기초'}   # 기둥·표지판은 코드 생성
    poles = [e for e in entries if e['이름'] == '기둥']
    assert poles and all(e.get('생성') == '기둥' and e['높이'] > 0 and e['지름'] > 0 for e in poles)


def test_translate_and_format():
    lines = ['CreateMeshBuilder,\n', 'AddVertex, 0.1, 0.0, -0.05, 0.0, 1.0, 0.0,\n', 'AddFace, 0, 1, 2,\n']
    out = assembly.translate_lines(lines, [-3.3, 1.2, 0.05])
    assert out[1] == 'AddVertex, -3.2, 1.2, 0.0, 0.0, 1.0, 0.0,\n'
    assert out[0] == lines[0] and out[2] == lines[2]


def test_missing_template_message(tmp_path):
    with pytest.raises(FileNotFoundError, match='assembly.json'):
        CSVManager.template_lines(str(tmp_path), 'SP_토공용')


def _spec(name):
    return copy.deepcopy(assembly.load_assembly(SEMI)[name])


def _by_name(placed):
    return {p.name: p for p in placed}


def _box(lines, texture=None):
    """AddVertex 외곽 (texture 를 주면 그 텍스처 블록만)"""
    verts, cur_v, tex = [], [], None
    blocks = []
    for l in lines + ['CreateMeshBuilder,\n']:
        key = l.split(',')[0].strip().lower()
        if key == 'createmeshbuilder':
            blocks.append((cur_v, tex))
            cur_v, tex = [], None
        elif key == 'addvertex':
            cur_v.append([float(x) for x in l.split(',')[1:7]])
        elif key == 'loadtexture':
            tex = l.split(',')[1].strip()
    verts = [v for vs, t in blocks for v in vs if texture is None or t == texture]
    return [(min(v[k] for v in verts), max(v[k] for v in verts)) for k in range(3)]


def _image_normal(part, texture):
    """판에서 그 이미지가 붙은 면의 법선"""
    lines = part.lines
    tex_of_block, cur, normals = [], [], []
    for l in lines + ['CreateMeshBuilder,\n']:
        key = l.split(',')[0].strip().lower()
        if key == 'createmeshbuilder':
            if cur:
                normals.append(cur)
            cur = {'n': [], 'tex': None}
        elif key == 'addvertex':
            cur['n'].append(tuple(round(float(x), 3) for x in l.split(',')[4:7]))
        elif key == 'loadtexture':
            cur['tex'] = l.split(',')[1].strip()
    return {n for b in normals if b['tex'] == texture for n in b['n']}


def test_attachment_structure():
    """기둥은 설치점, 기초는 기둥 하단. 표지판은 템플릿에 적지 않고 규칙으로 붙는다."""
    for name, spec in assembly.load_assembly(SEMI).items():
        attach = {e['이름']: e['부착'] for e in spec['부품']}
        assert set(attach) <= {'기둥', '기초'}, name
        if '기둥' in attach:
            assert attach['기둥'] == assembly.ROOT, name
        else:
            assert name.endswith('터널용') and '벽기울기' in spec, name
        if '기초' in attach:
            assert attach['기초'] == '기둥.하단', name


@pytest.mark.parametrize('template', TEMPLATES)
def test_sign_plates_by_rule(template):
    kind, structure = signrules.split_template_name(template)
    placed = _by_name(assembly.place(SEMI, template))
    expected = ['반경판', '표지면'] if kind in ('SP', 'PS', 'BC', 'EC') else ['표지면']
    plates = {n: p for n, p in placed.items() if p.part == '생성:판'}
    assert sorted(plates) == sorted(expected)
    for p in plates.values():
        # 판의 부착점은 중심 하나, 판 중심 = 기준점
        assert p.points == {'중심': p.origin}
        box = _box(p.lines)
        assert [(lo + hi) / 2 for lo, hi in box] == pytest.approx(list(p.origin), abs=1e-4)
    signs = assembly.load_sign_config(SEMI)
    sign = placed['표지면']
    w, h = signs['판']['표지면']['폭'], signs['판']['표지면']['높이']
    if structure == '터널':
        # 설치점 = 벽에 붙은 표지면 기준점, 선로(+x)를 본다
        assert sign.origin == pytest.approx(tuple(_spec(template)['설치점']))
        assert all(n[0] > 0.9 for n in _image_normal(sign, assembly.SIGN_TEXTURE))
        if '반경판' in placed:
            assert _box(placed['반경판'].lines)[1][0] > _box(sign.lines)[1][1]   # 표지면 위
        return
    pole = placed['기둥']
    top = pole.points['상단']
    # 맨 위 판 위 가장자리 = 기둥 꼭대기, 판끼리 겹치지 않고 아래로 쌓인다
    boxes = [_box(placed[n].lines) for n in expected]
    assert boxes[0][1][1] == pytest.approx(top[1])
    for upper, lower in zip(boxes, boxes[1:]):
        assert lower[1][1] == pytest.approx(upper[1][0])
    box = _box(sign.lines)
    assert box[0][1] - box[0][0] == pytest.approx(w) and box[1][1] - box[1][0] == pytest.approx(h)
    assert box[2][0] < pole.origin[2] < box[2][1]                       # 판이 기둥을 감싼다
    radius = next(e['지름'] for e in _spec(template)['부품'] if e['이름'] == '기둥') / 2
    for name, b in zip(expected, boxes):
        if structure == '토공':
            assert placed[name].origin[0] == pytest.approx(top[0])     # 기둥 축 가운데
        else:
            assert b[0][0] == pytest.approx(top[0] - radius)            # 기둥 뒷면에서 선로 쪽으로
            assert b[0][1] > top[0] + radius


@pytest.mark.parametrize('kind, face', [('BC', -1), ('SP', -1), ('EC', 1), ('PS', 1)])
@pytest.mark.parametrize('structure', ['토공', '교량', '터널'])
def test_radius_image_faces_entering_train(kind, face, structure):
    """반경판 R 이미지는 곡선에 들어가는 열차 쪽: SP·BC 앞(-z), PS·EC 뒤(+z)"""
    plate = _by_name(assembly.place(SEMI, f'{kind}_{structure}용'))['반경판']
    normals = _image_normal(plate, 'R.png')
    assert normals and all(n[2] * face > 0.9 for n in normals)


def test_tunnel_wall_tilt():
    """벽기울기는 표지면 중심(설치점)을 축으로 돈다: 위가 선로(+x)에서 멀어진다"""
    spec = _spec('BC_터널용')
    del spec['표지판']                      # 자동 배치 규칙으로
    tilted = _by_name(assembly.place(SEMI, 'BC_터널용', spec))
    spec['벽기울기'] = 0.0
    upright = _by_name(assembly.place(SEMI, 'BC_터널용', spec))
    assert tilted['표지면'].origin == upright['표지면'].origin == tuple(spec['설치점'])

    def top_x(part):
        verts = _vertices(part.lines)
        y_max = max(v[1] for v in verts)
        return max(v[0] for v in verts if v[1] > y_max - 1e-3)
    assert top_x(upright['표지면']) == pytest.approx(max(v[0] for v in _vertices(upright['표지면'].lines)))
    assert top_x(tilted['표지면']) < top_x(upright['표지면'])
    assert tilted['반경판'].origin[0] < upright['반경판'].origin[0]


def test_pole_height_moves_sign():
    """자동 배치 규칙은 기둥 꼭대기를 기준으로 판을 놓는다"""
    spec = _spec('BC_토공용')
    del spec['표지판']
    before = _by_name(assembly.place(SEMI, 'BC_토공용', spec))
    height = before['기둥'].points['상단'][1] - before['기둥'].origin[1]
    next(e for e in spec['부품'] if e['이름'] == '기둥')['높이'] = height + 0.5
    after = _by_name(assembly.place(SEMI, 'BC_토공용', spec))
    assert after['기둥'].origin == before['기둥'].origin
    for name in ('표지면', '반경판'):
        assert after[name].origin[1] - before[name].origin[1] == pytest.approx(0.5), name
    top = max(float(l.split(',')[2]) for l in after['기둥'].lines if l.startswith('AddVertex'))
    assert top == pytest.approx(after['기둥'].points['상단'][1], abs=1e-3)


def test_sign_size_change():
    """표지판 설정의 판 크기만 바꾸면 판이 바뀌고, 아래 판의 기준점은 그만큼 내려간다"""
    signs = copy.deepcopy(assembly.load_sign_config(SEMI))
    spec = _spec('SP_토공용')
    del spec['표지판']
    before = _by_name(assembly.place(SEMI, 'SP_토공용', spec, signs))
    signs['판']['반경판']['높이'] = 0.4
    signs['판']['표지면']['폭'] = 0.45
    after = _by_name(assembly.place(SEMI, 'SP_토공용', spec, signs))
    box = _box(after['표지면'].lines)
    assert box[0][1] - box[0][0] == pytest.approx(0.45)
    assert after['표지면'].origin[1] - before['표지면'].origin[1] == pytest.approx(-0.1)
    assert after['반경판'].origin[1] - before['반경판'].origin[1] == pytest.approx(-0.05)  # 위 가장자리는 기둥 꼭대기


def test_stored_layout_is_rule_result():
    """assembly.json 의 판 배치 데이터는 처음 자동 배치 규칙이 만든 그대로다"""
    signs = assembly.load_sign_config(SEMI)
    for name, spec in assembly.load_assembly(SEMI).items():
        stored = spec['표지판']
        rest = {k: v for k, v in spec.items() if k != '표지판'}
        assert stored == signrules.auto_layout(name, rest, signs), name
        assert assembly.sign_layout(name, rest, signs) == stored


def _plate_layout(template):
    spec = _spec(template)
    return spec, {item['이름']: item for item in spec['표지판']}


def test_move_one_plate():
    """판 하나의 위치만 바꾸면 그 판만 움직인다 (판끼리·기둥과 부착 관계 없음)"""
    spec, items = _plate_layout('BC_토공용')
    before = _by_name(assembly.place(SEMI, 'BC_토공용', spec))
    items['반경판']['위치'] = [items['반경판']['위치'][0] + 0.3, items['반경판']['위치'][1] - 0.8, 0.0]
    after = _by_name(assembly.place(SEMI, 'BC_토공용', spec))
    moved = [a - b for a, b in zip(after['반경판'].origin, before['반경판'].origin)]
    assert moved == pytest.approx([0.3, -0.8, 0.0])
    assert [a - b for a, b in zip(_box(after['반경판'].lines)[0], _box(before['반경판'].lines)[0])] == pytest.approx([0.3, 0.3])
    for name in ('표지면', '기둥'):
        assert after[name].origin == before[name].origin and after[name].lines == before[name].lines


def test_rotate_one_plate():
    """회전 z 90 이면 판 중심은 그대로, 가로·세로가 바뀐다"""
    spec, items = _plate_layout('SP_토공용')
    items['표지면']['회전'] = [0, 0, 90]
    plate = _by_name(assembly.place(SEMI, 'SP_토공용', spec))['표지면']
    box = _box(plate.lines)
    assert [(lo + hi) / 2 for lo, hi in box] == pytest.approx(list(plate.origin), abs=1e-4)
    assert box[0][1] - box[0][0] == pytest.approx(0.2) and box[1][1] - box[1][0] == pytest.approx(0.3)
    assert plate.rotation == (0, 0, 90)


def test_flip_plate_turns_image_around():
    """회전 y 180 이면 이미지가 뒤(+z)를 본다 — PS·EC 반경판이 이렇게 만들어진다"""
    spec, items = _plate_layout('BC_토공용')
    assert _image_normal(_by_name(assembly.place(SEMI, 'BC_토공용', spec))['반경판'], 'R.png') == {(0.0, 0.0, -1.0)}
    items['반경판']['회전'] = [0, 180, 0]
    assert _image_normal(_by_name(assembly.place(SEMI, 'BC_토공용', spec))['반경판'], 'R.png') == {(0.0, 0.0, 1.0)}


def test_add_plates_freely():
    """기둥 하나에 판을 더 붙일 수 있다 (같은 판 설정을 여러 번, 이름만 다르게)"""
    spec, items = _plate_layout('PC_토공용')
    spec['표지판'] += [
        {'이름': '표지면_뒤', '판': '표지면', '위치': [0.0, 0.8, 0.0], '회전': [0, 180, 0]},
        {'이름': '반경판_옆', '판': '반경판', '위치': [0.4, 1.0, 0.0], '회전': [0, 90, 0], '두께': 0.02},
    ]
    placed = _by_name(assembly.place(SEMI, 'PC_토공용', spec))
    assert {'표지면', '표지면_뒤', '반경판_옆'} <= set(placed)
    side = _box(placed['반경판_옆'].lines)       # y 90: 폭이 z 로, 두께가 x 로
    assert side[2][1] - side[2][0] == pytest.approx(0.5) and side[0][1] - side[0][0] == pytest.approx(0.02)
    assert placed['반경판_옆'].origin == pytest.approx(tuple(r + d for r, d in zip(spec['설치점'], [0.4, 1.0, 0.0])))


def test_stored_layout_ignores_pole_change():
    """판 배치 데이터가 있으면 기둥을 바꿔도 판은 사용자가 둔 자리 그대로다"""
    spec, _ = _plate_layout('BC_토공용')
    before = _by_name(assembly.place(SEMI, 'BC_토공용', spec))
    next(e for e in spec['부품'] if e['이름'] == '기둥')['높이'] = 3.0
    after = _by_name(assembly.place(SEMI, 'BC_토공용', spec))
    assert after['표지면'].origin == before['표지면'].origin


@pytest.mark.parametrize('item, message', [
    ({'이름': '표지면', '판': '표지면', '위치': [0, 0, 0]}, '겹칩니다'),
    ({'이름': '새판', '판': '없는판', '위치': [0, 0, 0]}, '없는판'),
])
def test_bad_plate_item(item, message):
    spec, _ = _plate_layout('PC_토공용')
    spec['표지판'].append(item)
    with pytest.raises(ValueError, match=message):
        assembly.place(SEMI, 'PC_토공용', spec)


def test_sign_name_clash():
    spec = _spec('PC_토공용')
    spec['부품'][-1]['이름'] = '표지면'
    with pytest.raises(ValueError, match='겹칩니다'):
        assembly.place(SEMI, 'PC_토공용', spec)


@pytest.mark.parametrize('ref, message', [('없는부품.상단', '앞에 없습니다'), ('기둥.중간', '부착점')])
def test_bad_attachment(ref, message):
    spec = _spec('PC_토공용')
    spec['부품'][-1]['부착'] = ref
    with pytest.raises(ValueError, match=message):
        assembly.place(SEMI, 'PC_토공용', spec)


def test_parametric_plate():
    lines = parametric.plate_lines(0.5, 0.3, 0.05, 'R.png', 'curve.png')
    box = _box(lines)
    assert [round(hi - lo, 6) for lo, hi in box] == [0.5, 0.3, 0.05]
    assert [(lo + hi) / 2 for lo, hi in box] == pytest.approx([0, 0, 0])   # 판 중심 = 원점
    textures = re.findall(r'LoadTexture, ([^,]+),', ''.join(lines))
    assert textures == ['R.png', 'curve.png', parametric.PLATE_SIDE]
    # 앞면 이미지: 앞(-z)에서 볼 때 왼쪽 위가 (0, 0)
    verts = [l for l in lines if l.startswith('AddVertex')][:4]
    uvs = [l for l in lines if l.startswith('SetTextureCoordinates')][:4]
    first = [float(x) for x in verts[0].split(',')[1:4]]
    assert first[0] < 0 and first[1] == 0.15 and uvs[0].split(',')[2:4] == [' 0.0', ' 0.0']
    with pytest.raises(ValueError):
        parametric.plate_lines(0.5, 0.3, 0, 'R.png')


def _vertices(lines):
    return [tuple(float(v) for v in l.split(',')[1:7]) for l in lines if l.startswith('AddVertex')]


def test_parametric_pole_shape():
    lines = parametric.pole_lines(2.0, 0.06, sides=8)
    assert sum(l.startswith('CreateMeshBuilder') for l in lines) == 2
    verts = _vertices(lines)
    ys = [v[1] for v in verts]
    assert min(ys) == pytest.approx(0) and max(ys) == pytest.approx(2.0)
    assert max(math.hypot(v[0], v[2]) for v in verts) == pytest.approx(0.03, abs=1e-4)
    assert assembly.part_height(lines) == pytest.approx(2.0)


@pytest.mark.parametrize('lines', [parametric.pole_lines(1.5, 0.05, sides=12),
                                   parametric.plate_lines(0.5, 1.5, 0.05, 'R.png', 'curve.png'),
                                   parametric.plate_lines(0.3, 1.5, 0.01, '표지.png')], ids=['기둥', '판', '판_한면'])
def test_parametric_faces_point_outward(lines):
    blocks, cur = [], None
    for l in lines:
        if l.startswith('CreateMeshBuilder'):
            cur = {'v': [], 'f': []}
            blocks.append(cur)
        elif l.startswith('AddVertex'):
            cur['v'].append([float(x) for x in l.split(',')[1:4]])
        elif l.startswith('AddFace'):
            cur['f'].append([int(x) for x in l.split(',')[1:] if x.strip()])
    centre = (0.0, 0.75 if '기둥' in lines[0] else 0.0, 0.0)   # 기둥은 아래 가운데, 판은 중심이 원점
    for b in blocks:
        for f in b['f']:
            p0, p1, p2 = (b['v'][i] for i in f[:3])
            a = [p1[k] - p0[k] for k in range(3)]
            c = [p2[k] - p0[k] for k in range(3)]
            n = (a[1] * c[2] - a[2] * c[1], a[2] * c[0] - a[0] * c[2], a[0] * c[1] - a[1] * c[0])
            mid = [sum(b['v'][i][k] for i in f) / len(f) for k in range(3)]
            assert sum(n[k] * (mid[k] - centre[k]) for k in range(3)) > 0


@pytest.mark.parametrize('kwargs', [dict(height=0, diameter=0.05), dict(height=1, diameter=-1),
                                    dict(height=1, diameter=0.05, sides=2)])
def test_parametric_pole_rejects_bad_input(kwargs):
    with pytest.raises(ValueError):
        parametric.pole_lines(**kwargs)


def test_generated_pole_diameter_changes_mesh():
    spec = copy.deepcopy(assembly.load_assembly(SEMI)['BC_토공용'])
    pole = next(e for e in spec['부품'] if e['이름'] == '기둥')
    pole['지름'] = 0.2
    placed = {p.name: p for p in assembly.place(SEMI, 'BC_토공용', spec)}
    xs = [v[0] for v in _vertices(placed['기둥'].lines)]
    assert max(xs) - min(xs) == pytest.approx(0.2, abs=1e-3)
    assert placed['기둥'].part == '생성:기둥'
    with pytest.raises(ValueError):
        parametric.generate({'생성': '없는부품'})


@pytest.mark.parametrize('template', TEMPLATES)
def test_assembled_csv_origin_is_install_point(template):
    """조립한 CSV 는 설치점 x·y 를 뺀 좌표 (z 는 그대로), 설치점은 .freeobj (옆 거리, y) 로 간다"""
    root = assembly.install_point(SEMI, template)
    placed = assembly.place(SEMI, template)
    track = _box([l for p in placed for l in p.lines])
    local = _box(CSVManager.template_lines(SEMI, template))
    for k, shift in enumerate((-root[0], -root[1], 0.0)):
        assert local[k][0] == pytest.approx(track[k][0] + shift, abs=1e-4)
        assert local[k][1] == pytest.approx(track[k][1] + shift, abs=1e-4)
    assert assembly.freeobj_placement(SEMI, template) == (pytest.approx(-root[0]), pytest.approx(root[1]))
    assert CSVManager.template_placement(SEMI, template) == assembly.freeobj_placement(SEMI, template)


def test_monolithic_template_uses_offset_setting():
    """통짜 CSV 템플릿은 설치점이 없어 구조물별 offset 설정을 쓴다"""
    high = os.path.join(CURVE_PATHS.source_root, '고속철도')
    assert CSVManager.template_placement(high, 'BC_토공용') is None
