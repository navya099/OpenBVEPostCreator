"""용산목포KTX 샘플 노선(호남고속선 구간)과 생성 결과 비교 — 정방향, 파정 없음

샘플: myopenbveroutes/용산목포KTX
  - 호남고속철도/info/curve_info.txt, pitch_info.txt : 샘플 제표를 만든 원본 선형 정보 (25m 간격)
  - 호남고속선.txt 에서 제표 파일을 오프셋 124625 로 Include → 파일 안 위치 = 표지판 글자 = 노선 측점
"""
import collections
import os
import re
from pathlib import Path

import pandas as pd
import pytest

from common.generator_factory import GeneratorFactory
from config import CURVE_PATHS, GRADE_PATHS, KM_PATHS, GeneratorPaths
from conftest import FALLBACK_FONT
from controller.state import AppState

FIX = Path(__file__).parent / 'fixtures' / 'honam_hsr'
SHORT = {'거리표': 'km', '곡선표': 'curve', '기울기표': 'pitch'}
PATHS = {'거리표': KM_PATHS, '곡선표': CURVE_PATHS, '기울기표': GRADE_PATHS}
INFO = {'거리표': '', '곡선표': str(FIX / 'curve_info.txt'), '기울기표': str(FIX / 'pitch_info.txt')}

pytestmark = [
    pytest.mark.skipif(FALLBACK_FONT is None, reason='한글 폰트 없음'),
    pytest.mark.skipif(not os.path.isdir(KM_PATHS.source_root), reason='assets 없음'),
]

_POST = re.compile(r'^\s*([\d.]+),\.freeobj (\d+);(\d+);')
_INDEX = re.compile(r'\.freeobj\((\d+)\)\s*(\S+)')


def _posts(path):
    rows = []
    for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
        m = _POST.match(line)
        if m:
            rows.append((round(float(m.group(1)), 3), int(m.group(2)), int(m.group(3))))
    return rows


def _kinds(path):
    """인덱스 → 제표 종류 (SP, PC, BVC, 45000 …). IP 번호는 샘플이 구간별로 다시 매겨서 비교에서 뺀다."""
    out = {}
    for m in _INDEX.finditer(Path(path).read_text(encoding='utf-8-sig')):
        name = os.path.basename(m.group(2).replace('\\', '/'))
        out[int(m.group(1))] = re.sub(r'^V?IP\d+_', '', name)[:-len('.csv')]
    return out


@pytest.fixture(scope='module')
def structure_excel(tmp_path_factory):
    path = tmp_path_factory.mktemp('s') / 'structure.xlsx'
    with pd.ExcelWriter(path) as w:
        pd.DataFrame().to_excel(w, sheet_name='교량', header=False, index=False)
        pd.DataFrame().to_excel(w, sheet_name='터널', header=False, index=False)
    return str(path)


@pytest.mark.parametrize('kind, prefix, start, end, first_index', [
    ('곡선표', '오송공주', 0, 45000, 5226),
    ('기울기표', '오송공주', 0, 45000, 5246),
    ('거리표', '정읍광주', 132000, 182434.49, 6573),
])
def test_matches_honam_hsr_sample(kind, prefix, start, end, first_index, structure_excel, tmp_path, fallback_font):
    target = tmp_path / 'BVE' / 'Object' / 'x'
    state = AppState(start_station=start, end_station=end, alignment_type='고속철도', posttype=kind,
                     structure_excel_path=structure_excel, target_directory=str(target),
                     start_index=first_index, info_path=INFO[kind],
                     offset={'토공': (0, 0), '교량': (0, 0), '터널': (0, 0)}, track_mode='double',
                     track_direction={'main': 1, 'sub': -1}, track_index={'main': 0, 'sub': 1})
    logs = []
    GeneratorFactory.GENERATORS[kind](state, logs.append,
                                      GeneratorPaths(PATHS[kind].source_root, str(tmp_path / 'work'))).generate()
    assert logs[-1] == '모든 작업이 완료됐습니다.', logs

    short = SHORT[kind]
    mine = _posts(target / f'{short}_post.txt')
    sample = _posts(FIX / f'{prefix}{short}_post.txt')
    assert sample
    # 위치·선로·인덱스가 순서까지 같아야 한다
    assert mine == sample
    # 같은 인덱스가 같은 종류의 제표(SP/PC/…, BVC/VIP/EVC, 거리표 글자)를 가리켜야 한다
    mk, sk = _kinds(target / f'{short}_index.txt'), _kinds(FIX / f'{prefix}{short}_index.txt')
    assert collections.Counter(mk[i] for _, _, i in mine) == collections.Counter(sk[i] for _, _, i in sample)
    assert mk == sk
