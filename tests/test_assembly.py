"""부품 조립식 템플릿 (assets/<제표>/<노선>/assembly.json + parts/)"""
import copy
import math
import os
import re

import pytest

from config import CURVE_PATHS
from infrastructure import assembly, parametric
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
    assert {u.split('/')[0] for u in used} == {'기초', '표지판'}
    # 기둥은 파일이 아니라 높이·지름으로 코드 생성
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


def test_attachment_structure():
    """기둥은 설치점, 기초는 기둥 하단, 표지면은 기둥 상단, 나머지 표지판은 표지면에 붙는다"""
    for name, spec in assembly.load_assembly(SEMI).items():
        attach = {e['이름']: e['부착'] for e in spec['부품']}
        root = '기둥' if '기둥' in attach else '표지면'
        assert attach[root] == assembly.ROOT, name
        if '기초' in attach:
            assert attach['기초'] == '기둥.하단', name
        if root == '기둥':
            assert attach['표지면'] == '기둥.상단', name
        for sub in ('반경판', '뒷판', '부속'):
            if sub in attach:
                assert attach[sub] == '표지면.하단', name


def _spec(name):
    return copy.deepcopy(assembly.load_assembly(SEMI)[name])


def _by_name(placed):
    return {p.name: p for p in placed}


def test_pole_height_moves_sign():
    """기둥 높이를 바꾸면 기둥 상단에 붙은 표지면과, 표지면에 붙은 반경판·뒷판이 그만큼 따라간다"""
    spec = _spec('BC_토공용')
    before = _by_name(assembly.place(SEMI, 'BC_토공용', spec))
    height = before['기둥'].points['상단'][1] - before['기둥'].origin[1]
    next(e for e in spec['부품'] if e['이름'] == '기둥')['높이'] = height + 0.5
    after = _by_name(assembly.place(SEMI, 'BC_토공용', spec))
    assert after['기둥'].origin == before['기둥'].origin                 # 기둥 아래는 그대로
    for name in ('표지면', '반경판', '뒷판'):
        dy = after[name].origin[1] - before[name].origin[1]
        assert dy == pytest.approx(0.5), name
    # 기둥 메시도 실제로 늘어난다
    top = max(float(l.split(',')[2]) for l in after['기둥'].lines if l.startswith('AddVertex'))
    assert top == pytest.approx(after['기둥'].points['상단'][1], abs=1e-3)


def test_moving_sign_moves_its_attachments():
    spec = _spec('SP_토공용')
    before = _by_name(assembly.place(SEMI, 'SP_토공용', spec))
    entry = next(e for e in spec['부품'] if e['이름'] == '표지면')
    entry['위치'] = [entry['위치'][0] + 0.2, entry['위치'][1] - 0.1, entry['위치'][2]]
    after = _by_name(assembly.place(SEMI, 'SP_토공용', spec))
    for name in ('표지면', '반경판', '부속'):
        assert after[name].origin[0] - before[name].origin[0] == pytest.approx(0.2)
        assert after[name].origin[1] - before[name].origin[1] == pytest.approx(-0.1)
    assert after['기둥'].origin == before['기둥'].origin and after['기초'].origin == before['기초'].origin


def test_swap_sign_part():
    """표지판 종류 바꾸기: 부품 경로만 바꾸면 같은 부착점에 다른 표지판이 붙는다"""
    spec = _spec('PC_토공용')
    entry = next(e for e in spec['부품'] if e['이름'] == '표지면')
    entry['부품'] = '표지판/표지면_교량·토공'
    placed = _by_name(assembly.place(SEMI, 'PC_토공용', spec))
    assert placed['표지면'].part == '표지판/표지면_교량·토공'
    assert placed['표지면'].origin[1] == pytest.approx(placed['기둥'].points['상단'][1] + entry['위치'][1])


@pytest.mark.parametrize('ref, message', [('없는부품.상단', '앞에 없습니다'), ('기둥.중간', '부착점')])
def test_bad_attachment(ref, message):
    spec = _spec('PC_토공용')
    spec['부품'][-1]['부착'] = ref
    with pytest.raises(ValueError, match=message):
        assembly.place(SEMI, 'PC_토공용', spec)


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


def test_parametric_pole_faces_point_outward():
    lines = parametric.pole_lines(1.5, 0.05, sides=12)
    blocks, cur = [], None
    for l in lines:
        if l.startswith('CreateMeshBuilder'):
            cur = {'v': [], 'f': []}
            blocks.append(cur)
        elif l.startswith('AddVertex'):
            cur['v'].append([float(x) for x in l.split(',')[1:4]])
        elif l.startswith('AddFace'):
            cur['f'].append([int(x) for x in l.split(',')[1:] if x.strip()])
    centre = (0.0, 0.75, 0.0)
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
