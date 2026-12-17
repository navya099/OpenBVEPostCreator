"""일반철도 곡선표 조립식 템플릿 — 파라메트릭 기둥 + 기둥 앞(뒤)면에 붙는 반경판 하나"""
import os

import pytest

from config import CURVE_PATHS
from infrastructure import assembly, signrules
from infrastructure.csvmanager import CSVManager
from tests.test_assembly import _box, _by_name, _image_normal

GENERAL = os.path.join(CURVE_PATHS.source_root, '일반철도')
TEMPLATES = [f'{k}_{s}용' for k in ('SP', 'BC', 'EC', 'PS') for s in ('토공', '교량')]
EMPTY = [f'{k}_{s}용' for k in ('CP', 'PC') for s in ('토공', '교량')]


def test_templates_are_assembled():
    """도형 있는 템플릿은 assembly.json, 빈 CP·PC 는 통짜 CSV 그대로"""
    assert sorted(assembly.load_assembly(GENERAL)) == sorted(TEMPLATES)
    assert sorted(f[:-4] for f in os.listdir(GENERAL) if f.endswith('.csv')) == sorted(EMPTY)
    config = assembly.load_sign_config(GENERAL)
    assert config['종류'] == '곡선표' and config['기둥방식'] == '앞면'
    assert set(config['판']) == {'반경판'} and config['옆면'] == 'curve.png'


@pytest.mark.parametrize('template', TEMPLATES)
def test_radius_plate_on_pole_face(template):
    """반경판 하나가 기둥 가운데, 기둥 앞면(SP·BC, R 이 -z) 또는 뒷면(PS·EC, R 이 +z) 에 붙는다.
    토공은 기둥 꼭대기보다 0.05m 솟고 교량은 꼭대기에 맞춘다."""
    kind, structure = signrules.split_template_name(template)
    placed = _by_name(assembly.place(GENERAL, template))
    assert {n for n, p in placed.items() if p.part == '생성:판'} == {'반경판'}
    radius = next(e['지름'] for e in assembly.load_assembly(GENERAL)[template]['부품'] if e['이름'] == '기둥') / 2
    plate = placed['반경판']
    box = _box(plate.lines)
    assert box[0] == pytest.approx((-0.25, 0.25))
    assert box[2][1] - box[2][0] == pytest.approx(0.002)
    back = kind in ('PS', 'EC')
    if back:
        assert box[2][0] == pytest.approx(radius)
    else:
        assert box[2][1] == pytest.approx(-radius)
    above = 0.05 if structure == '토공' else 0.0
    assert box[1][1] == pytest.approx(placed['기둥'].points['상단'][1] + above)
    assert _image_normal(plate, 'R.png') == {(0.0, 0.0, 1.0 if back else -1.0)}
    assert (0.0, 0.0, -1.0 if back else 1.0) in _image_normal(plate, 'curve.png')   # 뒷면 (옆면도 curve.png)


@pytest.mark.parametrize('template', TEMPLATES)
def test_generator_lines_keep_radius_texture(template):
    """생성기가 바꿀 R.png 가 그대로 남는다 (표지.png 는 없다)"""
    lines = CSVManager.template_lines(GENERAL, template)
    textures = {ln.split(',')[1].strip() for ln in lines if ln.lower().startswith('loadtexture')}
    assert 'R.png' in textures and assembly.SIGN_TEXTURE not in textures
