"""도시철도 조립식 템플릿 — 거리표: 기둥 옆에 떨어져 서는 판, 터널은 벽에서 직각으로 내민 판. 기울기표: 같은 방식, 이미지는 뒤(+z).
곡선표: 기둥의 선로 쪽 면에 붙어 선로를 보는 판, 속도제한표는 곡선표 원점 기준 CSV 로 뒤에 붙는다."""
import os

import pytest

from config import CURVE_PATHS, GRADE_PATHS, KM_PATHS
from infrastructure import assembly
from infrastructure.csvmanager import CSVManager
from tests.test_assembly import _box, _by_name, _image_normal
from tools.split_parts import Block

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


# ---- 곡선표 ----

CURVE = os.path.join(CURVE_PATHS.source_root, '도시철도')
CURVE_TEMPLATES = [f'{k}_{s}용' for k in ('SP', 'PC', 'CP', 'PS', 'BC', 'EC') for s in ('토공', '교량', '터널')]


def test_curve_templates_are_assembled():
    assert sorted(assembly.load_assembly(CURVE)) == sorted(CURVE_TEMPLATES)
    csvs = sorted(f for f in os.listdir(CURVE) if f.endswith('.csv'))
    assert csvs == [f'속도제한표-{s}용.csv' for s in ('교량', '터널', '토공')]
    config = assembly.load_sign_config(CURVE)
    assert config['기둥방식'] == '선로면' and set(config['판']) == {'표지면'}


@pytest.mark.parametrize('template', [t for t in CURVE_TEMPLATES if not t.endswith('터널용')])
def test_curve_plate_faces_track_on_pole(template):
    """0.3×0.21 판이 기둥의 선로 쪽 면에 붙어 선로(+x)를 본다. 위 끝 = 기둥 꼭대기 - 0.038."""
    placed = _by_name(assembly.place(CURVE, template))
    radius = next(e['지름'] for e in assembly.load_assembly(CURVE)[template]['부품'] if e['이름'] == '기둥') / 2
    box = _box(placed['표지면'].lines)
    assert box[0][0] == pytest.approx(radius)
    assert box[1] == pytest.approx((placed['기둥'].points['상단'][1] - 0.248, placed['기둥'].points['상단'][1] - 0.038))
    assert box[2] == pytest.approx((-0.15, 0.15))
    assert (1.0, 0.0, 0.0) in _image_normal(placed['표지면'], assembly.SIGN_TEXTURE)


def _centre(lines, texture):
    blocks, cur = [], None
    for ln in lines:
        if ln.split(',')[0].strip().lower() == 'createmeshbuilder':
            cur = []
            blocks.append(cur)
        if cur is not None and ln.strip() and not ln.strip().startswith(';'):
            cur.append(ln.rstrip('\n'))
    vs = [v for b in map(Block, blocks) if b.texture == texture for v in b.vertices]
    return [(min(v[k] for v in vs) + max(v[k] for v in vs)) / 2 for k in range(3)]


@pytest.mark.parametrize('structure', ['토공', '교량', '터널'])
def test_speed_limit_sign_keeps_position_relative_to_curve_sign(structure, tmp_path):
    """속도제한표 CSV 는 곡선표 원점 기준 — 곡선표 뒤에 붙이면 원래처럼 표지 중심에서 (0.125, 0.457) 떨어진다"""
    out = CSVManager.copy_and_export_csv(f'SP_{structure}용', 'out', CURVE, str(tmp_path), {},
                                         append_files=(os.path.join(CURVE, f'속도제한표-{structure}용.csv'),))
    lines = open(out, encoding='utf-8').readlines()
    sign, speed = _centre(lines, 'SP.png'), _centre(lines, 'R.png')
    assert [speed[k] - sign[k] for k in range(3)] == pytest.approx([0.125, 0.457, 0.0], abs=0.001)


# ---- 기울기표: VIP 기울기판 하나, 이미지는 뒤(+z) 한쪽 ----

GRADE = os.path.join(GRADE_PATHS.source_root, '도시철도')
GRADE_IMAGE = 'VIP_기울기표.png'


def test_grade_templates_are_assembled():
    assert sorted(assembly.load_assembly(GRADE)) == [f'VIP_{s}용' for s in ('교량', '터널', '토공')]
    assert sorted(f[:-4] for f in os.listdir(GRADE) if f.endswith('.csv')) == \
        sorted(f'{k}_{s}용' for k in ('BVC', 'EVC') for s in ('토공', '교량', '터널'))
    config = assembly.load_sign_config(GRADE)
    assert config['기둥방식'] == '옆' and config['벽방식'] == '깃발'
    assert set(config['판']) == {'기울기판'} and config['판']['기울기판']['뒤집기']


@pytest.mark.parametrize('template', ['VIP_토공용', 'VIP_교량용'])
def test_grade_plate_beside_pole_image_back(template):
    """0.238×0.15 기울기판이 기둥 면에 닿아 선로 쪽으로, 위 끝 = 기둥 꼭대기 - 0.02, 이미지는 뒤(+z)"""
    placed = _by_name(assembly.place(GRADE, template))
    radius = next(e['지름'] for e in assembly.load_assembly(GRADE)[template]['부품'] if e['이름'] == '기둥') / 2
    box = _box(placed['기울기판'].lines)
    assert box[0] == pytest.approx((radius, radius + 0.238))
    assert box[1][1] == pytest.approx(placed['기둥'].points['상단'][1] - 0.02)
    assert _image_normal(placed['기울기판'], GRADE_IMAGE) == {(0.0, 0.0, 1.0)}


def test_grade_tunnel_flag_image_back():
    placed = _by_name(assembly.place(GRADE, 'VIP_터널용'))
    box = _box(placed['기울기판'].lines)
    assert box[0] == pytest.approx((0.0, 0.238)) and box[1] == pytest.approx((-0.075, 0.075))
    assert _image_normal(placed['기울기판'], GRADE_IMAGE) == {(0.0, 0.0, 1.0)}
