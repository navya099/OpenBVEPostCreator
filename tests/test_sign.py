"""표지판 목록(Sign): 제너레이터 plan() → (편집) → export() 흐름"""
import os
import re
from pathlib import Path

import pandas as pd
import pytest

from common.generator_factory import GeneratorFactory
from config import CURVE_PATHS, GRADE_PATHS, KM_PATHS, GeneratorPaths
from conftest import FALLBACK_FONT
from controller.state import AppState
from model.sign import Sign

FIX = Path(__file__).parent / 'fixtures' / 'honam_hsr'
PATHS = {'거리표': KM_PATHS, '곡선표': CURVE_PATHS, '기울기표': GRADE_PATHS}
SHORT = {'거리표': 'km', '곡선표': 'curve', '기울기표': 'pitch'}
OFFSET = {'토공': (3.0, 0.5), '교량': (2.5, 0.0), '터널': (2.0, 1.0)}


def test_sign_defaults_and_names():
    s = Sign('곡선표', station=1000, label_station=124625, point='PS', design_point='SP', no=3, structure='교량')
    assert s.template == 'SP_교량용'          # 템플릿은 설계 주요점
    assert s.name == 'IP3_PS'                 # 이름·글자는 운영 주요점
    assert s.offset(OFFSET) == (2.5, 0.0)
    s.x, s.y = -4.0, None
    assert s.offset(OFFSET) == (-4.0, 0.0)    # 비어 있는 값만 기본값

    k = Sign('거리표', station=800, label_station=1000, point='km표')
    assert k.design_point == 'km표' and k.template == 'km표_토공용' and k.name == '1000'
    assert Sign('기울기표', station=1, label_station=1, point='BVC', no=7).name == 'VIP7_BVC'
    assert Sign.from_dict(k.to_dict()) == k


def test_sign_rejects_unknown_kind_and_source():
    with pytest.raises(ValueError):
        Sign('신호표', station=0, label_station=0, point='x')
    with pytest.raises(ValueError):
        Sign('거리표', station=0, label_station=0, point='km표', source='?')


@pytest.fixture
def structure_excel(tmp_path):
    path = tmp_path / 's.xlsx'
    with pd.ExcelWriter(path) as w:
        pd.DataFrame([['A교', 1100, 1300, 200]]).to_excel(w, sheet_name='교량', header=False, index=False)
        pd.DataFrame().to_excel(w, sheet_name='터널', header=False, index=False)
    return str(path)


def _generator(kind, tmp_path, excel):
    target = tmp_path / 'BVE' / 'Object' / 'x'
    state = AppState(start_station=0, end_station=3000, alignment_type='준고속철도', posttype=kind,
                     structure_excel_path=excel, target_directory=str(target), start_index=100,
                     alignment_path=str(FIX / ('curve_info.txt' if kind == '곡선표' else 'pitch_info.txt')),
                     offset=OFFSET, track_mode='single', track_direction={'main': -1, 'sub': None},
                     track_index={'main': 0, 'sub': None})
    logs = []
    gen = GeneratorFactory.GENERATORS[kind](state, logs.append, GeneratorPaths(PATHS[kind].source_root,
                                                                                str(tmp_path / 'w')))
    return gen, target


@pytest.mark.skipif(FALLBACK_FONT is None, reason='한글 폰트 없음')
@pytest.mark.skipif(not os.path.isdir(KM_PATHS.source_root), reason='assets 없음')
def test_plan_edit_export_km(tmp_path, structure_excel, fallback_font):
    """plan() 은 파일을 만들지 않고, 테이블에서 바꾼 x·y 가 export() 구문에 그대로 반영된다"""
    gen, target = _generator('거리표', tmp_path, structure_excel)
    signs = gen.plan()
    assert [(s.station, s.point, s.structure) for s in signs] == [
        (0, 'km표', '토공'), (200, 'm표', '토공'), (400, 'm표', '토공'), (600, 'm표', '토공'), (800, 'm표', '토공'),
        (1000, 'km표', '토공'), (1200, 'm표', '교량'), (1400, 'm표', '토공'), (1600, 'm표', '토공'),
        (1800, 'm표', '토공'), (2000, 'km표', '토공'), (2200, 'm표', '토공'), (2400, 'm표', '토공'),
        (2600, 'm표', '토공'), (2800, 'm표', '토공')]
    assert not target.exists()

    signs[1].x, signs[1].y = 5.0, 1.5
    gen.export(signs)
    lines = (target / 'km_post.txt').read_text(encoding='utf-8').splitlines()
    assert lines[0] == '0.0,.freeobj 0;100;-3.0;0.5;0;,;토공'
    assert lines[6] == '1200.0,.freeobj 0;106;-2.5;0.0;0;,;교량'
    assert lines[1] == '200.0,.freeobj 0;101;-5.0;1.5;0;,;토공'   # 방향(-1) × 표지판 x


@pytest.mark.skipif(FALLBACK_FONT is None, reason='한글 폰트 없음')
@pytest.mark.skipif(not os.path.isdir(KM_PATHS.source_root), reason='assets 없음')
@pytest.mark.parametrize('kind', ['곡선표', '기울기표'])
def test_plan_edit_export_curve_grade(kind, tmp_path, structure_excel, fallback_font):
    gen, target = _generator(kind, tmp_path, structure_excel)
    signs = gen.plan()
    assert signs and all(s.kind == kind and s.source == 'auto' for s in signs)
    assert not target.exists()

    signs[0].x, signs[0].y = 7.0, 2.0
    gen.export(signs)
    post = (target / f'{SHORT[kind]}_post.txt').read_text(encoding='utf-8')
    first = re.findall(r'^\s*([\d.]+),\.freeobj 0;(\d+);([-\d.]+);([-\d.]+);', post, re.M)
    assert first[0][2:] == ('-7.0', '2.0')
    assert [int(i) for _, i, *_ in first] == list(range(100, 100 + len(signs)))
    # 템플릿 이름으로 만든 CSV 가 결과로 복사된다
    assert all((target / f'{s.name}.csv').exists() for s in signs)
