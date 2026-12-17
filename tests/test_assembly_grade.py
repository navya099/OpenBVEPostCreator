"""준고속 기울기표 (BVC·VIP·EVC) 조립식 템플릿 — 기초 부품 + 파라메트릭 기둥 + 규칙 배치 표지판"""
import os

import pytest

from config import GRADE_PATHS
from infrastructure import assembly, signrules
from tests.test_assembly import _box, _by_name, _image_normal, _vertices

GRADE = os.path.join(GRADE_PATHS.source_root, '준고속철도')
TEMPLATES = [f'{k}_{s}용' for k in ('BVC', 'VIP', 'EVC') for s in ('토공', '교량', '터널')]
GRADE_IMAGE = 'VIP_기울기표.png'


def test_templates_are_assembled():
    assert sorted(assembly.load_assembly(GRADE)) == sorted(TEMPLATES)
    assert not [f for f in os.listdir(GRADE) if f.endswith('.csv')]
    assert assembly.load_sign_config(GRADE)['종류'] == '기울기표'


@pytest.mark.parametrize('template', TEMPLATES)
def test_textures_for_generator(template):
    """표지면은 종류 이름(BVC.png …), VIP 는 기울기판 VIP_기울기표.png — 생성기가 생성 이미지 이름으로 바꾼다"""
    kind = template.split('_')[0]
    textures = {ln.split(',')[1].strip() for ln in assembly.assemble_lines(GRADE, template)
                if ln.lower().startswith('loadtexture')}
    assert f'{kind}.png' in textures and assembly.SIGN_TEXTURE not in textures
    assert (GRADE_IMAGE in textures) == (kind == 'VIP')


@pytest.mark.parametrize('template', [t for t in TEMPLATES if not t.endswith('터널용')])
def test_plates_on_pole_front(template):
    """얇은 판이 기둥 앞(-z)에 붙고, 기둥 뒷면에서 선로(+x) 쪽으로 내민다. 꼭대기부터 아래로 쌓는다."""
    placed = _by_name(assembly.place(GRADE, template))
    pole = placed['기둥']
    radius = next(e['지름'] for e in assembly.load_assembly(GRADE)[template]['부품'] if e['이름'] == '기둥') / 2
    names = (['기울기판'] if template.startswith('VIP') else []) + ['표지면']
    assert sorted(n for n, p in placed.items() if p.part == '생성:판') == sorted(names)
    boxes = [_box(placed[n].lines) for n in names]
    assert boxes[0][1][1] == pytest.approx(pole.points['상단'][1])
    gap = assembly.load_sign_config(GRADE)['간격']
    for upper, lower in zip(boxes, boxes[1:]):
        assert lower[1][1] == pytest.approx(upper[1][0] - gap)
    for box in boxes:
        assert box[0][0] == pytest.approx(-radius)                     # 기둥 뒷면에서
        assert box[2][1] == pytest.approx(-radius)                     # 판 뒷면이 기둥 앞면에 닿는다
        assert box[2][1] - box[2][0] == pytest.approx(0.005)
    assert _image_normal(placed['표지면'], assembly.SIGN_TEXTURE) == {(0.0, 0.0, -1.0), (0.0, 0.0, 1.0)}
    if '기울기판' in placed:
        assert _image_normal(placed['기울기판'], GRADE_IMAGE) == {(0.0, 0.0, -1.0)}


@pytest.mark.parametrize('kind', ['BVC', 'VIP', 'EVC'])
def test_tunnel_wall(kind):
    """터널: 원점은 벽(x=0) 위. 표지면은 벽에 붙어 선로(+x)를 보고, VIP 는 그 위에 기울기판을 벽과 직각으로."""
    template = f'{kind}_터널용'
    spec = assembly.load_assembly(GRADE)[template]
    placed = _by_name(assembly.place(GRADE, template))
    sign = placed['표지면']
    assert sign.origin == pytest.approx(tuple(spec['표지면위치']))
    assert all(n[0] > 0.99 for n in _image_normal(sign, assembly.SIGN_TEXTURE))
    assert min(v[0] for v in _vertices(sign.lines)) == pytest.approx(spec['표지면위치'][0] - 0.0025, abs=0.02)
    if kind == 'VIP':
        flag = placed['기울기판']
        assert _box(flag.lines)[1][0] > _box(sign.lines)[1][1] + 0.25           # 표지면 위
        assert _image_normal(flag, GRADE_IMAGE) and all(n[2] < -0.99 for n in _image_normal(flag, GRADE_IMAGE))
    else:
        assert set(placed) == {'표지면'} and spec['표지면위치'][1] == 0.0


def test_vip_tunnel_keeps_height_relative_to_bvc():
    """VIP 터널 표지면은 원래처럼 BVC·EVC 보다 낮다 (같은 터널 offset 으로 놓아도 원래 높이 관계)"""
    vip = _by_name(assembly.place(GRADE, 'VIP_터널용'))['표지면'].origin
    bvc = _by_name(assembly.place(GRADE, 'BVC_터널용'))['표지면'].origin
    assert vip[1] == pytest.approx(bvc[1] - 0.236, abs=0.002)


def test_template_coordinates_near_pole():
    for template in TEMPLATES:
        verts = [v for p in assembly.place(GRADE, template) for v in _vertices(p.lines)]
        assert max(abs(c) for v in verts for c in (v[0], v[2])) < 1.0, template


def test_grade_rule_plates():
    assert signrules.grade_plates('VIP') == [('기울기판', '기울기판', '앞'), ('표지면', '표지면', '앞')]
    assert signrules.grade_plates('BVC') == [('표지면', '표지면', '앞')]


# ---- 일반철도 기울기표: VIP 기울기판 하나 (BVC·EVC 는 빈 통짜 CSV) ----

GENERAL = os.path.join(GRADE_PATHS.source_root, '일반철도')
GENERAL_TEMPLATES = [f'VIP_{s}용' for s in ('토공', '교량', '터널')]


def test_general_templates_are_assembled():
    assert sorted(assembly.load_assembly(GENERAL)) == sorted(GENERAL_TEMPLATES)
    assert sorted(f[:-4] for f in os.listdir(GENERAL) if f.endswith('.csv')) == \
        sorted(f'{k}_{s}용' for k in ('BVC', 'EVC') for s in ('토공', '교량', '터널'))
    config = assembly.load_sign_config(GENERAL)
    assert set(config['판']) == {'기울기판', '기울기판_벽'} and config['벽방식'] == '깃발'


@pytest.mark.parametrize('template', GENERAL_TEMPLATES[:2])
def test_general_vip_on_pole_front(template):
    """기울기판(0.5×0.4) 하나가 기둥 앞(-z) 에 붙어 선로 쪽으로 내민다. 위 끝 = 기둥 꼭대기."""
    placed = _by_name(assembly.place(GENERAL, template))
    assert {n for n, p in placed.items() if p.part == '생성:판'} == {'기울기판'}
    radius = next(e['지름'] for e in assembly.load_assembly(GENERAL)[template]['부품'] if e['이름'] == '기둥') / 2
    box = _box(placed['기울기판'].lines)
    assert box[0] == pytest.approx((-radius, 0.5 - radius))
    assert box[1][1] == pytest.approx(placed['기둥'].points['상단'][1])
    assert box[2][1] == pytest.approx(-radius)
    assert _image_normal(placed['기울기판'], GRADE_IMAGE) == {(0.0, 0.0, -1.0)}
    textures = {ln.split(',')[1].strip() for ln in assembly.assemble_lines(GENERAL, template)
                if ln.lower().startswith('loadtexture')}
    assert GRADE_IMAGE in textures and assembly.SIGN_TEXTURE not in textures


def test_general_vip_tunnel_flag():
    """터널: 벽에 붙는 표지면 없이 기울기판이 벽과 직각으로 선로 쪽에 내민다 (벽기울기만큼 기운다).
    원점 = 벽 위 점, 판의 벽 쪽 끝 가운데 = 표지면위치."""
    spec = assembly.load_assembly(GENERAL)['VIP_터널용']
    placed = _by_name(assembly.place(GENERAL, 'VIP_터널용'))
    assert set(placed) == {'기울기판'} and spec['벽기울기'] == pytest.approx(5.5)
    xs = [v[0] for v in _vertices(placed['기울기판'].lines)]
    assert min(xs) == pytest.approx(spec['표지면위치'][0], abs=0.01) and max(xs) > 0.2
    normal = _image_normal(placed['기울기판'], GRADE_IMAGE)
    assert normal == {(0.0, 0.0, -1.0)}
