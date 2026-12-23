"""곡선표·기울기표 역방향

- 오브젝트 위치·템플릿 CSV는 설계 기준
- 표지판 내용(측점 글자, 주요점 이름, 기울기 부호, 구배거리)은 운영 방향 기준
"""
import pytest

from common.stationmanager import StationMapper
from model.curve.ipdata import IPdata
from model.grade.vipdata import VIPdata

OFFSET = {'토공': (3.3, 0), '교량': (3.0, 0), '터널': (4.5, 0)}
# 설계 0 ~ 12077.5 를 역방향 123629.5 부터 운영
REVERSE = StationMapper(brokenchain=999, is_reverse=True, forward_end=12077.5, reverse_start=123629.5)


class Structures:
    def __init__(self):
        self.seen = []

    def define_bridge_tunnel_at_station(self, sta):
        self.seen.append(sta)
        return '토공'


def test_station_mapper_forward():
    m = StationMapper(brokenchain=-100)
    assert m.label(1000) == 900
    assert m.structure_station(1000) == 900
    assert m.curve_type('SP') == 'SP' and m.vip_type('BVC') == 'BVC'
    assert m.slopes(0.003, -0.005) == (0.003, -0.005)


def test_station_mapper_reverse():
    assert REVERSE.label(0) == 135707
    assert REVERSE.label(12077.5) == 123629.5
    assert REVERSE.structure_station(1000) == 1000          # 파정 무시, 구조물은 설계측점
    assert [REVERSE.curve_type(t) for t in ['SP', 'PC', 'CP', 'PS', 'BC', 'EC']] == \
        ['PS', 'CP', 'PC', 'SP', 'EC', 'BC']
    assert [REVERSE.vip_type(t) for t in ['BVC', 'VIP', 'EVC']] == ['EVC', 'VIP', 'BVC']
    assert REVERSE.slopes(0.003, -0.005) == (0.005, -0.003)


def test_reverse_curve_build(tmp_path):
    from curvepost.curve_processor import CurveProcessor

    calls, created = [], []
    proc = CurveProcessor(str(tmp_path), str(tmp_path), 'x/Object/c', '고속철도', OFFSET, 1, lambda m: None)
    proc.processor.process = lambda *a, **k: calls.append(a[1:7])
    proc.factory.create = lambda ip, sign, *a: created.append((sign.point, sign.station))
    proc.filter.filter = lambda ipdatas, s, e: [(ipdatas[0], [['SP', 1000], ['PC', 1100], ['CP', 1300], ['PS', 1400]])]

    structures = Structures()
    proc.build(0, 12077.5, [IPdata(IPNO=3, radius=600)], structures, stations=REVERSE)

    # (설계 주요점, 표지 주요점, 측점 글자, 이미지 이름, 템플릿 CSV, 구조물)
    assert calls == [
        ('SP', 'PS', '134.707', 'IP3_PS', 'SP_토공용', '토공'),
        ('PC', 'CP', '134.607', 'IP3_CP', 'PC_토공용', '토공'),
        ('CP', 'PC', '134.407', 'IP3_PC', 'CP_토공용', '토공'),
        ('PS', 'SP', '134.307', 'IP3_SP', 'PS_토공용', '토공'),
    ]
    assert created == [('PS', 1000), ('CP', 1100), ('PC', 1300), ('SP', 1400)]  # 위치는 설계측점
    assert structures.seen == [1000, 1100, 1300, 1400]


def test_reverse_train_plate_and_template(monkeypatch, tmp_path):
    from curvepost.train.wrapper import TrainLineProcessorWrapper

    drawn, exported, radius = [], [], []
    monkeypatch.setattr(TrainLineProcessorWrapper, '_draw_station_plate', lambda self, *a: drawn.append(a))
    monkeypatch.setattr('curvepost.spiral_processor.SpiralProcessor.process',
                        lambda self, r, img, structure: radius.append(img))
    monkeypatch.setattr('curvepost.curveline.output_service.CurveOutputService.copy_and_export',
                        staticmethod(lambda src, work, openf, img, template, r, **k: exported.append((openf, img, template))))

    w = TrainLineProcessorWrapper(str(tmp_path), str(tmp_path))
    w.process(IPdata(IPNO=1, radius=600), 'PC', 'CP', '1.000', 'IP1_CP', 'PC_토공용', '토공')
    w.process(IPdata(IPNO=1, radius=600), 'SP', 'PS', '1.100', 'IP1_PS', 'SP_토공용', '토공')
    assert drawn == [('CP', '1.000', '0', 'IP1_CP'), ('PS', '1.100', '0', 'IP1_PS')]   # 표지는 운영 주요점
    assert exported == [('PC_토공용', 'IP1_CP', 'PC'), ('SP_토공용', 'IP1_PS', 'SP')]  # 텍스처 치환은 템플릿 기준
    assert radius == ['IP1_PS']


def test_reverse_metro_tcl_and_speed_limit(monkeypatch, tmp_path):
    from curvepost.metro import wrapper as metro

    made, exported = [], []

    class FakeCity:
        def __init__(self, curvetype, radius, cant, tcl, img, *a):
            made.append((curvetype, tcl))

        def process(self):
            pass

    monkeypatch.setattr(metro, 'CityLineProcess', FakeCity)
    monkeypatch.setattr(metro.CurveOutputService, 'copy_and_export',
                        staticmethod(lambda src, work, openf, img, template, r, append_files=(), **k: exported.append((template, len(append_files)))))

    ip = IPdata(IPNO=1, curvetype='완화곡선', radius=300, SP_STA=1000, PC_STA=1050, CP_STA=1200, PS_STA=1280)
    w = metro.CityLineProcessorWrapper(str(tmp_path), str(tmp_path))
    for design in ['SP', 'PC', 'CP', 'PS']:
        w.process(ip, design, REVERSE.curve_type(design), f'IP1_{design}', f'{design}_토공용', '토공', 80)
    # 완화곡선장은 그 자리(설계 SP→진입 50m, 설계 PS→진출 80m), 표지는 운영 주요점
    assert made == [('PS', 50), ('CP', None), ('PC', None), ('SP', 80)]
    # 속도제한표는 운영 방향 원곡선 시작(설계 CP 자리)에, 텍스처는 템플릿(설계) 기준
    assert exported == [('SP', 0), ('PC', 0), ('CP', 1), ('PS', 0)]


def _vips():
    return [
        VIPdata(VIPNO=1, isvcurve=False, VIP_STA=1000, prev_slope=0.0, next_slope=0.005),
        VIPdata(VIPNO=2, isvcurve=True, seg='볼록형', vradius=15000, BVC_STA=1900, VIP_STA=2000, EVC_STA=2100,
                prev_slope=0.005, next_slope=-0.002),
        VIPdata(VIPNO=3, isvcurve=False, VIP_STA=3500, prev_slope=-0.002, next_slope=0.0),
    ]


@pytest.mark.parametrize('stations, expected_vertical, expected_curve, expected_objs', [
    (StationMapper(),
     # (VIP, 거리, 기울기)
     [(1, 1000, 0.005), (2, 1500, -0.002), (3, 0, 0.0)],
     # (종류, 측점, 진입, 진출)
     [('VIP', 1000, 0.0, 0.005), ('BVC', 1900, 0.005, -0.002), ('VIP', 2000, 0.005, -0.002),
      ('EVC', 2100, 0.005, -0.002), ('VIP', 3500, -0.002, 0.0)],
     ['VIP1_VIP@1000', 'VIP2_BVC@1900', 'VIP2_VIP@2000', 'VIP2_EVC@2100', 'VIP3_VIP@3500']),
    (REVERSE,
     # 역방향: 운영 방향 다음 VIP = 설계상 이전 VIP
     [(1, 0, -0.0), (2, 1000, -0.005), (3, 1500, 0.002)],
     [('VIP', 134707, -0.005, -0.0), ('EVC', 133807, 0.002, -0.005), ('VIP', 133707, 0.002, -0.005),
      ('BVC', 133607, 0.002, -0.005), ('VIP', 132207, -0.0, 0.002)],
     ['VIP1_VIP@1000', 'VIP2_EVC@1900', 'VIP2_VIP@2000', 'VIP2_BVC@2100', 'VIP3_VIP@3500']),
])
def test_grade_build_direction(stations, expected_vertical, expected_curve, expected_objs, monkeypatch, tmp_path):
    from gradepost.profile_processor import ProfileProcessor

    vertical, curve, templates = [], [], []
    proc = ProfileProcessor(str(tmp_path), str(tmp_path), 'x/Object/p', '고속철도', OFFSET, 1, lambda m: None)
    proc.process_vertical = lambda vip, dist, key, struc, grade: vertical.append((vip.VIPNO, dist, grade))
    proc.process_verticulcurve = lambda vip, key, sta, prev, nxt: curve.append((key, sta, prev, nxt))
    monkeypatch.setattr('infrastructure.csvmanager.CSVManager.copy_and_export_csv',
                        staticmethod(lambda **k: templates.append((k['open_filename'], k['replacements']))))

    structures = Structures()
    objs = proc.build(0, 12077.5, _vips(), structures, stations=stations)

    assert vertical == expected_vertical
    assert curve == expected_curve
    assert [f'{o.filename}@{o.station}' for o in objs] == expected_objs
    assert [o.vcurve_type for o in objs] == [n.split('_')[1].split('@')[0] for n in expected_objs]
    assert structures.seen == [1000, 1900, 2000, 2100, 3500]
    # 템플릿·치환 대상은 설계 주요점, 치환 결과는 표지 이미지 이름
    open_name, repl = templates[1]
    design = 'BVC'
    assert open_name == f'{design}_토공용'
    assert repl[f'LoadTexture, {design}.png,'] == f'LoadTexture, {expected_objs[1].split("@")[0]}.png,'


def test_bve_vip_incoming_slope_from_previous_section():
    """BVE pitch 종곡선은 계단식이라 구간 첫 값은 종곡선 안 기울기다. 진입 기울기는 직전 구간의 마지막 값."""
    from gradepost.bve_vipdata_builder import BVEVIPDATABuilder
    sections = [[(0.0, 0.0)],
                [(1075.0, 0.00023), (1100.0, 0.00117), (1425.0, 0.0143), (1450.0, 0.015)],
                [(1710.0, -0.003)]]
    vips = BVEVIPDATABuilder().build(sections)
    assert [(v.prev_slope, v.next_slope) for v in vips] == [(0.0, 0.0), (0.0, 0.015), (0.015, -0.003)]
    assert vips[1].vradius == pytest.approx(25000)
    assert vips[2].seg == '볼록형'

