"""프로젝트: 저장/불러오기, 구간 재생성 정책, 내보내기 (용문홍천 샘플)"""
import json
import os
from pathlib import Path

import pytest

from common.generator_factory import GeneratorFactory
from config import CURVE_PATHS, GRADE_PATHS, KM_PATHS, GeneratorPaths
from conftest import FALLBACK_FONT
from model.curve.ipdata import IPdata
from model.sign import Sign
from project.project import DEFAULT_START_INDEX, Project
from project.service import ProjectService

FIX = Path(__file__).parent / 'fixtures' / 'yongmun_hongcheon'
OFFSET = {'토공': (3.0, 0.0), '교량': (2.8, 0.0), '터널': (2.5, 0.5)}
SRC = {'거리표': KM_PATHS, '곡선표': CURVE_PATHS, '기울기표': GRADE_PATHS}
SHORT = {'거리표': 'km', '곡선표': 'curve', '기울기표': 'pitch'}
START, END = 59050.0, 72000.0

needs_assets = [pytest.mark.skipif(FALLBACK_FONT is None, reason='한글 폰트 없음'),
                pytest.mark.skipif(not os.path.isdir(KM_PATHS.source_root), reason='assets 없음')]


def _project(tmp_path, alignment_type='준고속철도'):
    p = Project()
    p.inputs.alignment_path = str(FIX / 'bve_alignment.txt')
    p.inputs.structure_excel_path = str(FIX / '구조물.xlsx')
    p.inputs.structure_station_offset = 59057.455
    p.settings.alignment_type = alignment_type
    p.settings.offset = OFFSET
    p.settings.target_directory = str(tmp_path / 'BVE' / 'Object' / 'post')
    return p


def _service(p, tmp_path, logs=None):
    paths = {k: GeneratorPaths(v.source_root, str(tmp_path / 'work' / k)) for k, v in SRC.items()}
    return ProjectService(p, (logs if logs is not None else []).append, paths)


def _sign(kind='곡선표', station=100.0, point='SP', source='auto', **kw):
    return Sign(kind, station=station, label_station=station, point=point, source=source, **kw)


# ── 모델 ──────────────────────────────────────────────────────
def test_replace_range_keeps_user_signs():
    p = Project(signs=[_sign(station=50), _sign(station=100), _sign(station=200, source='edited', x=9.0),
                       _sign(station=300, point='PC', source='manual'), _sign(station=900),
                       _sign('기울기표', station=150, point='VIP')])
    new = [_sign(station=100), _sign(station=200), _sign(station=250, point='PS'), _sign(station=950)]
    assert [s.station for s in p.user_signs_in('곡선표', 100, 500)] == [200, 300]

    p.replace_range('곡선표', 100, 500, new, keep_user=True)
    curve = p.signs_of('곡선표')
    # 범위 밖(50, 900)은 그대로, 수정본(200)이 같은 자리 새 표지판보다 우선, 범위 밖 새 표지판(950)은 버림
    assert [(s.station, s.source) for s in curve] == [(50, 'auto'), (100, 'auto'), (200, 'edited'),
                                                      (250, 'auto'), (300, 'manual'), (900, 'auto')]
    assert next(s for s in curve if s.station == 200).x == 9.0
    assert len(p.signs_of('기울기표')) == 1

    p.replace_range('곡선표', 100, 500, new[:3], keep_user=False)
    assert [(s.station, s.source) for s in p.signs_of('곡선표')] == [
        (50, 'auto'), (100, 'auto'), (200, 'auto'), (250, 'auto'), (900, 'auto')]


def test_update_add_remove_sign():
    p = Project(signs=[_sign()])
    sid = p.signs[0].id
    p.update_sign(sid, x=4.0, structure='교량')
    assert (p.signs[0].x, p.signs[0].structure, p.signs[0].source) == (4.0, '교량', 'edited')
    with pytest.raises(AttributeError):
        p.update_sign(sid, source='auto')
    with pytest.raises(KeyError):
        p.update_sign('없음', x=1)
    added = p.add_sign(_sign('거리표', station=1234.5, point='km표'))
    assert added.source == 'manual' and p.find(added.id) is added
    p.remove_sign(sid)
    assert p.signs == [added]


def test_save_load_round_trip(tmp_path):
    p = _project(tmp_path)
    p.settings.start_index['곡선표'] = 100
    ip = IPdata(IPNO=3, curvetype='완화곡선', radius=600, cant=0.12, SP_STA=1000, PS_STA=1400)
    p.signs = [_sign(station=1000, no=3, params={'ip': ip, 'speed': 90}),
               _sign('거리표', station=2000, point='km표', source='manual', x=-3.5)]
    path = p.save(str(tmp_path / 'proj' / 'my'))  # 확장자는 자동으로
    assert path.endswith('my.bvepost') and p.path == path

    data = json.loads(Path(path).read_text(encoding='utf-8'))
    # 입력·대상 경로는 프로젝트 파일 기준 상대경로로 저장
    assert data['inputs']['alignment_path'].startswith('..') and not os.path.isabs(data['settings']['target_directory'])

    q = Project.load(path)
    assert q.inputs == p.inputs and q.settings == p.settings
    assert [s.to_dict() for s in q.signs] == [s.to_dict() for s in p.signs]
    assert q.signs[0].params['ip'] == ip            # IPdata·CurveDirection 복원
    assert q.settings.start_index == {**DEFAULT_START_INDEX, '곡선표': 100}


def test_load_rejects_other_files(tmp_path):
    bad = tmp_path / 'x.bvepost'
    bad.write_text('{"format": "something"}', encoding='utf-8')
    with pytest.raises(ValueError):
        Project.load(str(bad))
    bad.write_text('{"format": "bvepostcreator-project", "version": 99}', encoding='utf-8')
    with pytest.raises(ValueError, match='새 버전'):
        Project.load(str(bad))


def test_index_overlap_is_rejected(tmp_path):
    p = _project(tmp_path)
    p.settings.start_index = {'곡선표': 10, '기울기표': 11, '거리표': 4025}
    p.signs = [_sign(station=1), _sign(station=2), _sign('기울기표', station=1, point='VIP')]
    with pytest.raises(ValueError, match='겹칩니다'):
        _service(p, tmp_path).check_export()


def test_full_range_and_missing_inputs(tmp_path):
    p = _project(tmp_path)
    assert _service(p, tmp_path).full_range() == (59050.0, 91675.0)
    p.inputs.structure_excel_path = ''
    with pytest.raises(ValueError, match='구조물 엑셀'):
        _service(p, tmp_path).plan('곡선표')


# ── 생성·내보내기 (실제 에셋) ────────────────────────────────────
@pytest.mark.parametrize('kind', ['거리표', '곡선표', '기울기표'])
def test_project_export_matches_direct_run(kind, tmp_path, fallback_font):
    """프로젝트(계산 → 저장 → 불러오기 → 내보내기) 결과가 예전처럼 한 번에 실행한 결과와 같다"""
    for m in needs_assets:
        if m.args[0]:
            pytest.skip(m.kwargs['reason'])
    p = _project(tmp_path)
    service = _service(p, tmp_path)
    service.generate(kind, START, END)
    assert p.signs_of(kind)
    path = p.save(str(tmp_path / 'p.bvepost'))

    q = Project.load(path)
    _service(q, tmp_path).export()
    exported = Path(q.settings.target_directory)

    direct_target = tmp_path / 'direct' / 'BVE' / 'Object' / 'post'
    state = p.state_for(kind, START, END)
    state.target_directory = str(direct_target)
    logs = []
    GeneratorFactory.GENERATORS[kind](state, logs.append,
                                      GeneratorPaths(SRC[kind].source_root, str(tmp_path / 'dw'))).generate()
    assert logs[-1] == '모든 작업이 완료됐습니다.', logs[-3:]
    for name in (f'{SHORT[kind]}_post.txt', f'{SHORT[kind]}_index.txt'):
        assert (exported / name).read_text(encoding='utf-8') == (direct_target / name).read_text(encoding='utf-8')
    assert sorted(f.name for f in exported.iterdir()) == sorted(f.name for f in direct_target.iterdir())


def test_reverse_section_uses_line_end(tmp_path):
    """역방향 구간 생성: 표지 측점은 구간 끝이 아니라 노선(선형 파일) 끝 기준"""
    p = _project(tmp_path, '도시철도')
    p.settings.is_reverse = True
    p.settings.reverse_start = 1000.0
    service = _service(p, tmp_path)
    whole = {s.station: s.label_station for s in service.plan('거리표')[2]}
    part = service.plan('거리표', 70000, 80000)[2]
    assert part and all(whole[s.station] == s.label_station for s in part)
    # 노선 끝(91650) 의 운영측점이 reverse_start
    assert all(s.label_station == pytest.approx(1000.0 + 91650 - s.station) for s in part)


def test_update_point_and_station_rules():
    p = Project(signs=[Sign('곡선표', station=1000, label_station=1500, point='SP')])
    sid = p.signs[0].id
    p.update_sign(sid, station=1010)
    assert p.signs[0].label_station == 1510
    p.update_sign(sid, point='PC')
    assert (p.signs[0].point, p.signs[0].design_point) == ('PC', 'PC')
    with pytest.raises(ValueError):
        p.update_sign(sid, point='BVC')
    with pytest.raises(ValueError):
        p.update_sign(sid, structure='하천')

    p.settings.is_reverse = True          # 역방향: 운영 PS 자리는 설계 SP 템플릿, 측점 글자는 반대로
    p.update_sign(sid, point='PS', station=1000)
    s = p.signs[0]
    assert (s.point, s.design_point, s.label_station) == ('PS', 'SP', 1520)


# ── 임의 위치 표지판 (수동) ──────────────────────────────────────
def test_manual_sign_fills_from_alignment(tmp_path):
    p = _project(tmp_path)
    svc = _service(p, tmp_path)
    factory = svc.sign_factory()
    auto = {k: svc.plan(k)[2] for k in ('곡선표', '기울기표')}

    # 자동 표지판 자리에 같은 종류를 만들면 번호·주요점·표지 측점·구조물·제원이 같다
    for kind, signs in auto.items():
        ref = next((s for s in signs if s.structure != '토공'), signs[0])     # 교량·터널 판정도 같이 본다
        m = factory.make(kind, ref.station, point=ref.point)
        assert (m.no, m.point, m.design_point, m.label_station, m.structure, m.source) == \
            (ref.no, ref.point, ref.design_point, ref.label_station, ref.structure, 'manual')
        keys = ('speed',) if kind == '곡선표' else ('prev_slope', 'next_slope', 'distance')
        assert all(m.params[k] == ref.params[k] for k in keys)

    # 주요점·번호를 비우면 가장 가까운 IP 의 가장 가까운 주요점
    sp = next(s for s in auto['곡선표'] if s.point == 'SP')
    m = factory.make('곡선표', sp.station + 3)
    assert (m.no, m.point) == (sp.no, 'SP') and m.station == sp.station + 3
    # 번호를 정하면 그 IP
    last = auto['곡선표'][-1]
    assert factory.make('곡선표', sp.station, no=last.no).no == last.no
    with pytest.raises(ValueError):
        factory.make('곡선표', sp.station, no=99999)
    with pytest.raises(ValueError):
        factory.make('곡선표', sp.station, point='km표')

    # 거리표: 표지 측점이 1000 배수면 km표
    assert factory.make('거리표', 61000).point == 'km표'
    assert factory.make('거리표', 61234.5).point == 'm표'
    assert factory.make('거리표', 61234.5, structure='교량', x=5.0).structure == '교량'


def test_manual_sign_reverse_and_export(tmp_path, fallback_font):
    p = _project(tmp_path)
    p.settings.is_reverse = True
    p.settings.reverse_start = 1000.0
    svc = _service(p, tmp_path)
    ref = next(s for s in svc.plan('곡선표')[2] if s.point == 'PS')     # 운영 PS = 설계 SP
    m = svc.sign_factory().make('곡선표', ref.station, point='PS')
    assert (m.design_point, m.label_station, m.no) == ('SP', ref.label_station, ref.no)

    # 수동 표지판만으로도 내보낼 수 있고, 저장해도 그대로 남는다
    p.settings.is_reverse = False
    f = _service(p, tmp_path).sign_factory()
    p.add_sign(f.make('곡선표', 61234.5))
    p.add_sign(f.make('기울기표', 61234.5))
    p.add_sign(f.make('거리표', 61234.5))
    assert _service(p, tmp_path).export() == ['거리표', '곡선표', '기울기표']
    target = Path(p.settings.target_directory)
    assert '61234.5' in (target / 'curve_post.txt').read_text(encoding='utf-8')
    p.save(str(tmp_path / 'm.bvepost'))
    loaded = Project.load(str(tmp_path / 'm.bvepost'))
    assert [s.source for s in loaded.signs] == ['manual'] * 3
    assert loaded.signs[0].params['ip'].IPNO == p.signs[0].no
