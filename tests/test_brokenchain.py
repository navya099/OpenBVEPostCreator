"""파정 / 역방향 측점 규칙 테스트

규칙 (myopenbveroutes 샘플 노선 분석 결과):
  - 오브젝트 위치 = 설계측점 (노선 파일 좌표, BVE 측점 맞춤은 route.csv ``$Include(파일:오프셋)`` 이 담당)
  - 표지판 글자 = 운영측점
      정방향: 설계 + 파정
      역방향: 역방향 시작 측점 + 설계 끝 - 설계 (파정 값 미사용)
"""
import os
import re
from pathlib import Path

import pandas as pd
import pytest

from common.generator_factory import GeneratorFactory
from config import KM_PATHS, GeneratorPaths
from conftest import FALLBACK_FONT
from controller.state import AppState
from kmpost.kmbuilder import KMObjectBuilder

FIXTURES = Path(__file__).parent / 'fixtures' / 'seohae'
OFFSET = {'토공': (3.3, 0.0), '교량': (3.0, 0.5), '터널': (4.5, 0.0)}


class FlatStructures:
    def define_bridge_tunnel_at_station(self, sta):
        return '토공'

    def apply_after_station_to_structure(self, reverse_start, last_block):
        pass

    def reverse(self):
        pass


def _rows(results):
    return [(r[0].origin_sta, r[0].after_sta, r[1]) for r in results]


def test_forward_brokenchain_position_is_design_label_is_operational():
    # 설계 123km456.78 = 운영 104km111.44
    bc = 104111.44 - 123456.78
    b = KMObjectBuilder(123000, 124000, FlatStructures(), '일반철도', OFFSET, 200, 0, False, brokenchain=bc)
    rows = _rows(b.run())
    # 운영측점 103654.66 ~ 104654.66 범위의 200m 배수 지점
    assert [r[1] for r in rows] == [103800, 104000, 104200, 104400, 104600]
    # 위치는 설계측점 (운영 - 파정)
    assert [r[0] for r in rows] == pytest.approx([123145.34, 123345.34, 123545.34, 123745.34, 123945.34])
    assert rows[1][2] == 'km표'
    # 부동소수 오차 없이 기록
    assert rows[1][0] == 123345.34


def test_forward_without_brokenchain_is_unchanged():
    b = KMObjectBuilder(0, 1000, FlatStructures(), '도시철도', OFFSET, 100, 0, False)
    assert [(r[0], r[1]) for r in _rows(b.run())] == [(s, s) for s in range(0, 1000, 100)]


def test_reverse_ignores_brokenchain():
    a = KMObjectBuilder(0, 1000, FlatStructures(), '도시철도', OFFSET, 100, 500, True)
    b = KMObjectBuilder(0, 1000, FlatStructures(), '도시철도', OFFSET, 100, 500, True, brokenchain=-123.4)
    assert _rows(a.run()) == _rows(b.run())


def test_generator_range_is_not_shifted_by_brokenchain():
    from common.base_generator import BaseObjectGenerator
    state = AppState(start_station=123000, end_station=124000, brokenchain=-19345.34, isbrokenchain=True)
    assert BaseObjectGenerator(state, print).calculate_stations() == (123000, 124000)


# ── 서해선 홍성~송산 (설계: 홍성→송산 증가, 운영: 송산→홍성 증가) ─────────────────────
# 공구별 설계 범위는 각 공구 종단선형.txt 의 첫/끝 측점,
# 역방향 시작 측점 = 설계 끝 지점의 운영측점 (샘플의 글자 + 위치 합 - 설계 끝)
SEOHAE = {
    # 공구: (설계 시작, 설계 끝, 글자+위치 합, 첫 인덱스)
    '1공구': (0, 12077.5, 135707, 4025),
    '2공구': (12100, 20700, 135713, 4086),
    '3공구': (20700, 28234.99, 135702, 4129),
}

_FREEOBJ = re.compile(r'^([\d.]+),\.freeobj (\d+);(\d+);')


def _freeobjs(text):
    """km_post.txt 에서 (위치, 선로, 인덱스) 목록 추출 (오프셋/회전/주석은 비교하지 않음)"""
    out = []
    for line in text.splitlines():
        m = _FREEOBJ.match(line.strip())
        if m:
            out.append((float(m.group(1)), int(m.group(2)), int(m.group(3))))
    return out


@pytest.mark.skipif(FALLBACK_FONT is None, reason='한글 폰트 없음')
@pytest.mark.skipif(not os.path.isdir(KM_PATHS.source_root), reason='assets 없음')
@pytest.mark.parametrize('gonggu', list(SEOHAE))
def test_reverse_matches_seohae_sample(gonggu, tmp_path, fallback_font):
    start, end, total, first_index = SEOHAE[gonggu]
    excel = tmp_path / 'structure.xlsx'
    with pd.ExcelWriter(excel) as w:
        pd.DataFrame().to_excel(w, sheet_name='교량', header=False, index=False)
        pd.DataFrame().to_excel(w, sheet_name='터널', header=False, index=False)

    target = tmp_path / 'BVE' / 'Object' / '서해선' / '홍성~송산' / gonggu / '궤도' / '선로제표' / '거리표'
    state = AppState(start_station=start, end_station=end, alignment_type='일반철도', posttype='거리표',
                     is_reverse=True, reverse_start=total - end,
                     structure_excel_path=str(excel), target_directory=str(target), start_index=first_index,
                     offset={'토공': (0, 0), '교량': (0, 0), '터널': (0, 0)},
                     track_mode='double', track_direction={'main': 1, 'sub': -1},
                     track_index={'main': 0, 'sub': 1})
    logs = []
    GeneratorFactory.GENERATORS['거리표'](state, logs.append, GeneratorPaths(KM_PATHS.source_root,
                                                                         str(tmp_path / 'work'))).generate()
    assert logs[-1] == '모든 작업이 완료됐습니다.', logs

    sample = FIXTURES / gonggu
    # 인덱스 파일(표지판 글자 = 운영측점)은 한 글자도 다르지 않아야 한다
    assert (target / 'km_index.txt').read_text(encoding='utf-8').splitlines() == \
        (sample / 'km_index.txt').read_text(encoding='utf-8-sig').splitlines()
    # 배치 위치(설계측점)·선로·인덱스가 샘플과 같아야 한다
    expected = _freeobjs((sample / 'km_post.txt').read_text(encoding='utf-8-sig'))
    assert expected
    assert _freeobjs((target / 'km_post.txt').read_text(encoding='utf-8')) == expected


def test_curve_sign_position_design_text_operational(tmp_path):
    from curvepost.curve_processor import CurveProcessor
    from common.stationmanager import StationMapper
    from model.curve.ipdata import IPdata

    class Structures:
        def define_bridge_tunnel_at_station(self, sta):
            seen.append(sta)
            return '토공'

    seen, texts, positions = [], [], []
    proc = CurveProcessor(str(tmp_path), str(tmp_path), 'x/Object/c', '일반철도', OFFSET, 1, lambda m: None)
    proc.processor.process = lambda ip, design_type, sign_type, text, *a: texts.append(text)
    proc.factory.create = lambda ip, ct, struc, station, *a: positions.append(station)

    ip = IPdata(IPNO=1, curvetype='원곡선', radius=800, BC_STA=123500, EC_STA=123700)
    proc.build(123000, 124000, [ip], Structures(), stations=StationMapper(brokenchain=-19345.34))
    assert positions == [123500, 123700]                 # 위치: 설계측점
    assert texts == ['104.155', '104.355']                # 글자: 운영측점(km)
    assert seen == pytest.approx([104154.66, 104354.66])  # 구조물 판정: 운영측점


def test_c3d_vip_station_not_shifted(tmp_path):
    from gradepost.c3d_vipdata_builder import C3DVIPDATABuilder
    path = tmp_path / 'v.xlsx'
    cols = ['번호', 'PVI 측점', '종단 진입부 경사', '종단 진출부 경사', '종단 원곡선 유형', '종단 원곡선 길이', '원곡선 반지름']
    pd.DataFrame([[1, 123500, 0, 5, '오목형', 40, 8000]], columns=cols).to_excel(path, index=False)
    assert [v.VIP_STA for v in C3DVIPDATABuilder().build(str(path))] == [123500]


def test_operational_range():
    from common.stationmanager import StationManager
    assert StationManager.operational_range(123000, 124000, -19345.34) == pytest.approx((103654.66, 104654.66))
    # 역방향은 파정 무시, 설계 끝 = 역방향 시작 측점
    assert StationManager.operational_range(0, 12077.5, 999, True, 123629.5) == (135707, 123629.5)


def test_prerun_station_validation():
    from controller.prerunsetup import PreRunSetup

    class NoDialogs:
        def select_option_list(self, options):
            raise AssertionError('대화상자를 띄우면 안 됨')

    logs = []
    assert PreRunSetup(NoDialogs(), AppState(start_station=1000, end_station=1000), logs.append).run() is False
    assert '끝 측점' in logs[-1]
