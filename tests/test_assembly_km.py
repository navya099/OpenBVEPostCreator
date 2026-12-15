"""준고속 거리표 (km표·m표) 조립식 템플릿 — 기초 부품 + 파라메트릭 기둥 + 규칙 배치 표지판"""
import os

import pytest

from config import KM_PATHS
from infrastructure import assembly, signrules
from tests.test_assembly import _box, _by_name, _image_normal, _vertices

KM = os.path.join(KM_PATHS.source_root, '준고속철도')
TEMPLATES = [f'{k}_{s}용' for k in ('km표', 'm표') for s in ('토공', '교량', '터널')]
SIZES = {'km표': (0.5, 0.3), 'm표': (0.25, 0.4)}


def _spec(name):
    return assembly.load_assembly(KM)[name]


def test_templates_are_assembled():
    """통짜 CSV 는 없고 assembly.json 으로 조립한다"""
    assert sorted(assembly.load_assembly(KM)) == sorted(TEMPLATES)
    assert not [f for f in os.listdir(KM) if f.endswith('.csv')]
    assert assembly.load_sign_config(KM)['종류'] == '거리표'


@pytest.mark.parametrize('template', TEMPLATES)
def test_sign_texture_is_template_kind(template):
    """표지면 텍스처는 조립할 때 종류 이름(km표.png / m표.png) — 생성기가 이것을 생성 이미지로 바꾼다"""
    textures = {ln.split(',')[1].strip() for ln in assembly.assemble_lines(KM, template)
                if ln.lower().startswith('loadtexture')}
    assert f'{template.split("_")[0]}.png' in textures and assembly.SIGN_TEXTURE not in textures


@pytest.mark.parametrize('template', [t for t in TEMPLATES if not t.endswith('터널용')])
def test_plate_on_pole(template):
    """판 하나, 위 가장자리 = 기둥 꼭대기. 토공은 기둥 가운데, 교량은 km표 가운데·m표 선로 쪽."""
    kind, structure = signrules.split_template_name(template)
    placed = _by_name(assembly.place(KM, template))
    assert placed['기둥'].origin == assembly.ORIGIN
    plate = placed['표지면']
    box = _box(plate.lines)
    w, h = SIZES[kind]
    assert box[0][1] - box[0][0] == pytest.approx(w) and box[1][1] - box[1][0] == pytest.approx(h)
    assert box[1][1] == pytest.approx(placed['기둥'].points['상단'][1])
    assert box[2][0] < 0 < box[2][1]                                  # 판이 기둥을 감싼다
    radius = next(e['지름'] for e in _spec(template)['부품'] if e['이름'] == '기둥') / 2
    if structure == '교량' and kind == 'm표':
        assert box[0][0] == pytest.approx(-radius)                     # 기둥 뒷면에서 선로(+x) 쪽으로
    else:
        assert plate.origin[0] == pytest.approx(0.0)
    assert _image_normal(plate, assembly.SIGN_TEXTURE) == {(0.0, 0.0, -1.0), (0.0, 0.0, 1.0)}


@pytest.mark.parametrize('kind', ['km표', 'm표'])
def test_tunnel_v_shape(kind):
    """터널: 벽(x=0)에 받침, 그 앞에 표지면 두 장을 V 자로 — 앞·뒤 열차가 한 장씩 본다"""
    placed = _by_name(assembly.place(KM, f'{kind}_터널용'))
    assert set(placed) == {'받침', '표지면_앞', '표지면_뒤'}
    config = assembly.load_sign_config(KM)
    gap = config['벽_간격']
    base = _box(placed['받침'].lines)
    assert base[0] == pytest.approx((0.0, gap))
    w, h = SIZES[kind]
    front = _box(placed['표지면_앞'].lines, assembly.SIGN_TEXTURE)
    back = _box(placed['표지면_뒤'].lines, assembly.SIGN_TEXTURE)
    # 원래 메시의 이미지 면: 벽 쪽 가장자리 x = 벽_간격, z = ∓폭·sin30, 꼭짓점 x = 벽_간격 + 폭·cos30, z = 0
    for box, sign in ((front, -1), (back, 1)):
        assert box[0] == pytest.approx((gap, gap + w * 3 ** 0.5 / 2), abs=1e-3)
        assert sorted(box[2]) == pytest.approx(sorted((0.0, sign * w / 2)), abs=1e-3)
        assert box[1] == pytest.approx((-h / 2, h / 2))
    assert _image_normal(placed['표지면_앞'], assembly.SIGN_TEXTURE) == {(0.5, 0.0, -0.866)}
    assert _image_normal(placed['표지면_뒤'], assembly.SIGN_TEXTURE) == {(0.5, 0.0, 0.866)}


def test_template_coordinates_near_pole():
    """선로까지 거리 같은 큰 값이 없다 (구조물별 offset 설정이 정한다)"""
    for template in TEMPLATES:
        verts = [v for p in assembly.place(KM, template) for v in _vertices(p.lines)]
        assert max(abs(c) for v in verts for c in (v[0], v[2])) < 1.0, template
