"""용문홍천 샘플 노선: bveparser 의 bve_alignment.txt 로 만든 곡선표·기울기표가 예전 curve_info·pitch_info 결과와 같은지

샘플: myopenbveroutes/용문홍천 — route.csv 가 용문~홍천 구간 파일을 오프셋 59057.455 로 Include 한다.
  - fixtures/yongmun_hongcheon/curve_info.txt, pitch_info.txt : 구간 파일만 따로 뽑은 예전 정보 (구간 측점 0~32600)
  - fixtures/yongmun_hongcheon/bve_alignment.txt : bveparser 로 route.csv 전체를 파싱한 것 중 59050~91650 (루트 측점)

루트 측점 = 구간 측점 + 59050 (블록 25m 에 맞춘 오프셋). 다른 점은 둘뿐이고 모두 선형 파일이 실제 루트와 맞다:
  1. 구간 첫 부분: 앞 구간(덕소~용문)에서 이어지는 곡선·종곡선 — 예전 정보에는 없다.
  2. VIP 5개: 구간 파일의 .pitch 위치(10520 …)에 오프셋 59057.455 를 더하면 다음 블록에 걸린다 → 실제 루트에서는 25m 뒤.

구조물 엑셀(fixtures/yongmun_hongcheon/구조물.xlsx, 노선의 용문~홍천/구조물.xlsx 그대로)은 구간 측점이라,
선형 파일과 쓸 때는 구조물 측점 보정값 = Include 오프셋 59057.455 를 준다.
"""
import os
import re
import tempfile
from pathlib import Path

import pandas as pd
import pytest

from common.generator_factory import GeneratorFactory
from config import CURVE_PATHS, GRADE_PATHS, GeneratorPaths
from conftest import FALLBACK_FONT
from controller.state import AppState

FIX = Path(__file__).parent / 'fixtures' / 'yongmun_hongcheon'
SHIFT = 59050
END = 32600

pytestmark = [
    pytest.mark.skipif(FALLBACK_FONT is None, reason='한글 폰트 없음'),
    pytest.mark.skipif(not os.path.isdir(CURVE_PATHS.source_root), reason='assets 없음'),
]

_POST = re.compile(r'^\s*([\d.]+),\.freeobj \d+;\d+;.*;(?:V?IP\d+_)?(\S+?)-(\S+)$')
INCLUDE_OFFSET = 59057.455


@pytest.fixture(scope='module')
def structure_excel(tmp_path_factory):
    path = tmp_path_factory.mktemp('s') / 'structure.xlsx'
    with pd.ExcelWriter(path) as w:
        pd.DataFrame().to_excel(w, sheet_name='교량', header=False, index=False)
        pd.DataFrame().to_excel(w, sheet_name='터널', header=False, index=False)
    return str(path)


def _run(kind, info, start, end, excel, tmp_path, structure_offset=0.0):
    out = Path(tempfile.mkdtemp(dir=tmp_path))
    state = AppState(start_station=start, end_station=end, alignment_type='일반철도', posttype=kind,
                     structure_excel_path=excel, target_directory=str(out / 'BVE' / 'Object' / 'x'),
                     start_index=100, alignment_path=str(info), structure_station_offset=structure_offset,
                     offset={'토공': (-3, 0), '교량': (-3, 0), '터널': (-3, 0)}, track_mode='single',
                     track_direction={'main': 1, 'sub': None}, track_index={'main': 0, 'sub': None})
    logs = []
    paths = {'곡선표': CURVE_PATHS, '기울기표': GRADE_PATHS}[kind]
    GeneratorFactory.GENERATORS[kind](state, logs.append, GeneratorPaths(paths.source_root, str(out / 'w'))).generate()
    assert logs[-1] == '모든 작업이 완료됐습니다.', logs[-5:]
    short = {'곡선표': 'curve', '기울기표': 'pitch'}[kind]
    rows = []
    for line in (Path(state.target_directory) / f'{short}_post.txt').read_text(encoding='utf-8-sig').splitlines():
        m = _POST.match(line.strip())
        if m:   # (측점, 주요점 종류, 구조물) — IP 번호는 뺀다
            rows.append((float(m.group(1)), m.group(2), m.group(3)))
    return rows


@pytest.mark.parametrize('kind, info, junction, moved', [
    ('곡선표', 'curve_info.txt', [(325.0, 'SP'), (375.0, 'PC'), (425.0, 'CP'), (425.0, 'PS')], {}),
    ('기울기표', 'pitch_info.txt', [(25.0, 'BVC'), (75.0, 'VIP'), (125.0, 'EVC')],
     {(s, 'VIP'): s + 25 for s in (10500.0, 12900.0, 20100.0, 24300.0, 26900.0)}),
])
def test_alignment_matches_info_files(kind, info, junction, moved, structure_excel, tmp_path, fallback_font):
    old = _run(kind, FIX / info, 0, END, structure_excel, tmp_path)
    new = _run(kind, FIX / 'bve_alignment.txt', SHIFT, SHIFT + END, structure_excel, tmp_path)
    assert old
    expected = [(moved.get(p[:2], p[0]), p[1]) for p in old] + junction
    assert sorted((s - SHIFT, k) for s, k, _ in new) == sorted(expected)


@pytest.mark.parametrize('kind, info', [('곡선표', 'curve_info.txt'), ('기울기표', 'pitch_info.txt')])
def test_structure_station_offset(kind, info, tmp_path, fallback_font):
    """구간 측점 구조물 엑셀 + 보정값(Include 오프셋)으로 선형 파일과 쓰면 구조물 판정이 예전 정보 파일 결과와 같다."""
    excel = str(FIX / '구조물.xlsx')
    old = {(s, k): t for s, k, t in _run(kind, FIX / info, 0, END, excel, tmp_path)}
    new = _run(kind, FIX / 'bve_alignment.txt', SHIFT, SHIFT + END, excel, tmp_path, INCLUDE_OFFSET)
    common = [(s - SHIFT, k, t) for s, k, t in new if (s - SHIFT, k) in old]
    assert len(common) >= 10
    assert [(s, k, old[(s, k)]) for s, k, _ in common] == common
    assert {'교량'} <= {t for *_, t in common}
    # 보정 없이 쓰면 구간 측점과 노선 측점이 어긋나 교량·터널을 못 찾는다
    bare = _run(kind, FIX / 'bve_alignment.txt', SHIFT, SHIFT + END, excel, tmp_path)
    assert {t for *_, t in bare} == {'토공'}
