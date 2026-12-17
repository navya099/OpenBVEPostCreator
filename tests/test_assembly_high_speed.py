"""고속철도 곡선표·거리표·기울기표 조립식 템플릿 — 준고속과의 차이 중심"""
import json
import os

import pytest

from config import CURVE_PATHS, GRADE_PATHS, KM_PATHS
from infrastructure import assembly
from tests.test_assembly import _box, _by_name, _image_normal

CURVE = os.path.join(CURVE_PATHS.source_root, '고속철도')
KM = os.path.join(KM_PATHS.source_root, '고속철도')
GRADE = os.path.join(GRADE_PATHS.source_root, '고속철도')


def _read(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


@pytest.mark.parametrize('folder', [CURVE, KM, GRADE])
def test_no_monolithic_csv(folder):
    assert not [f for f in os.listdir(folder) if f.endswith('.csv')]


def test_km_post_same_as_semi_high_speed():
    """고속 거리표는 원래 메시가 준고속과 같다 → 조립 정보·부품도 같다"""
    semi = os.path.join(KM_PATHS.source_root, '준고속철도')
    assert _read(os.path.join(KM, 'assembly.json')) == _read(os.path.join(semi, 'assembly.json'))


@pytest.mark.parametrize('template', [f'{k}_{s}용' for k in ('SP', 'PC', 'CP', 'PS', 'BC', 'EC') for s in ('토공', '교량')])
def test_curve_single_sign_centred_on_pole_front(template):
    """고속 곡선표: 반경판 없이 0.3×0.2 표지면 하나가 1.5m 기둥 앞(-z) 가운데, 위 끝 = 기둥 꼭대기. 콘크리트 기초."""
    placed = _by_name(assembly.place(CURVE, template))
    assert {n for n, p in placed.items() if p.part == '생성:판'} == {'표지면'}
    assert placed['기초'].part == '기초/콘크리트기초'
    box = _box(placed['표지면'].lines)
    assert box[0] == pytest.approx((-0.15, 0.15))
    assert box[1] == pytest.approx((1.3, 1.5))
    assert box[2][1] == pytest.approx(-0.025)
    assert _image_normal(placed['표지면'], assembly.SIGN_TEXTURE) == {(0.0, 0.0, -1.0), (0.0, 0.0, 1.0)}   # 앞·뒤 모두 표지


@pytest.mark.parametrize('kind', ['BVC', 'VIP', 'EVC'])
def test_grade_bridge_base_plate_and_single_sign(kind):
    """고속 기울기표 교량: 1.495m 기둥 + 바닥 앵커 판(베이스플레이트), VIP 도 기울기판 없이 표지면 하나"""
    placed = _by_name(assembly.place(GRADE, f'{kind}_교량용'))
    assert {n for n, p in placed.items() if p.part == '생성:판'} == {'표지면'}
    assert placed['기초'].part == '기초/베이스플레이트'
    base = _box(placed['기초'].lines)
    assert base[0] == pytest.approx((-0.09, 0.09), abs=0.001) and base[1] == pytest.approx((-0.005, 0.0))
    assert _box(placed['표지면'].lines)[1][1] == pytest.approx(1.495)
    textures = {ln.split(',')[1].strip() for ln in assembly.assemble_lines(GRADE, f'{kind}_교량용')
                if ln.lower().startswith('loadtexture')}
    assert f'{kind}.png' in textures and 'VIP_기울기표.png' not in textures
