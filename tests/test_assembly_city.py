"""도시철도 조립식 템플릿 — 거리표: 기둥 옆에 떨어져 서는 판, 터널은 벽에서 직각으로 내민 판"""
import os

import pytest

from config import KM_PATHS
from infrastructure import assembly
from tests.test_assembly import _box, _by_name, _image_normal

KM = os.path.join(KM_PATHS.source_root, '도시철도')
KM_TEMPLATES = [f'{k}_{s}용' for k in ('km표', 'm표') for s in ('토공', '교량', '터널')]


def test_km_templates_are_assembled():
    assert sorted(assembly.load_assembly(KM)) == sorted(KM_TEMPLATES)
    assert not [f for f in os.listdir(KM) if f.endswith('.csv')]
    config = assembly.load_sign_config(KM)
    assert config['기둥방식'] == '옆' and config['벽방식'] == '깃발'
    assert 'V각' not in config and '벽_간격' not in config


@pytest.mark.parametrize('template', [t for t in KM_TEMPLATES if not t.endswith('터널용')])
def test_km_plate_beside_pole(template):
    """0.2×0.25 판이 기둥 축 평면(z 0)에 서고, 안쪽 끝이 기둥 면에서 기둥_판_간격 떨어진다. 위 끝 = 기둥 꼭대기."""
    config = assembly.load_sign_config(KM)
    placed = _by_name(assembly.place(KM, template))
    assert {n for n, p in placed.items() if p.part == '생성:판'} == {'표지면'}
    radius = next(e['지름'] for e in assembly.load_assembly(KM)[template]['부품'] if e['이름'] == '기둥') / 2
    box = _box(placed['표지면'].lines)
    assert box[0][0] == pytest.approx(radius + config['기둥_판_간격'])
    assert box[0][1] - box[0][0] == pytest.approx(0.2)
    assert box[1][1] == pytest.approx(placed['기둥'].points['상단'][1])
    assert box[2] == pytest.approx((-0.005, 0.005))
    assert _image_normal(placed['표지면'], assembly.SIGN_TEXTURE) == {(0.0, 0.0, -1.0), (0.0, 0.0, 1.0)}


@pytest.mark.parametrize('kind', ['km표', 'm표'])
def test_km_tunnel_flag(kind):
    """터널: 판이 벽에서 0.058 떨어진 곳부터 벽과 직각으로 선로 쪽에 내민다"""
    placed = _by_name(assembly.place(KM, f'{kind}_터널용'))
    box = _box(placed['표지면'].lines)
    assert box[0] == pytest.approx((0.058, 0.258))
    assert box[1] == pytest.approx((-0.125, 0.125))
