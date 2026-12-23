import os
import pytest

from curvepost.bve_curvedata_builder import BVECURVEDATABuilder
from curvepost.curve_output_manager import CURVEOutputManager
from curvepost.curve_util import CurveDirection, get_curve_lines
from curvepost.preprocessor import CurvePreprocessor
from gradepost.bve_vipdata_builder import BVEVIPDATABuilder
from gradepost.grade_output_manager import GradeOutputManager
from gradepost.pitch_util import format_grade, get_vcurve_lines
from gradepost.preprocessor import VIPPreprocessor
from model.curve.curve_object_data import CurveObjectDATA
from model.grade.vip_object_data import VIPObjectDATA

OFFSET = {'토공': (3.3, 0.0), '교량': (3.0, 0.5), '터널': (4.5, 0.0)}

CURVE_ROWS = [
    ['0', '0', '0'],
    ['100', '-600', '50'], ['200', '-400', '80'], ['300', '-600', '50'], ['400', '0', '0'],
    ['500', '800', '60'], ['700', '0', '0'],
]


def test_curve_preprocess_and_build():
    rows = CurvePreprocessor.remove_duplicate_radius(CURVE_ROWS)
    sections = CurvePreprocessor.process_sections(rows)
    assert sections[0] == [(0, 0.0, 0.0)]
    ips = BVECURVEDATABuilder().build(sections)
    assert len(ips) == 2
    spiral, circle = ips
    assert spiral.curvetype == '완화곡선' and spiral.curve_direction == CurveDirection.LEFT
    assert (spiral.radius, spiral.cant) == (400, 80)
    assert (spiral.SP_STA, spiral.PC_STA, spiral.CP_STA, spiral.PS_STA) == (100, 200, 300, 400)
    assert circle.curvetype == '원곡선' and circle.curve_direction == CurveDirection.RIGHT
    assert (circle.IPNO, circle.radius, circle.BC_STA, circle.EC_STA) == (2, 800, 500, 700)
    assert get_curve_lines(circle) == [['BC', 500], ['EC', 700]]


def test_curve_flag():
    assert isinstance(CurvePreprocessor.get_builder('a.TXT'), BVECURVEDATABuilder)
    with pytest.raises(ValueError):
        CurvePreprocessor.get_builder('a.csv')


def test_grade_preprocess_and_build():
    rows = [['0', '0.002'], ['10', '0.002'], ['20', '-0.004'], ['200', '-0.003'], ['210', '-0.001'],
            ['220', '0.001']]
    lines = VIPPreprocessor.remove_duplicate_pitch(rows)
    sections = VIPPreprocessor.create_sections(lines)
    assert sections == [[(0.0, 0.002), (20.0, -0.004)], [(200.0, -0.003), (210.0, -0.001), (220.0, 0.001)]]
    vips = BVEVIPDATABuilder().build(sections)
    # 0: 시작, 20: 종곡선 없이 기울기만 바뀜, 200~220: 종곡선
    assert [(v.isvcurve, v.VIP_STA) for v in vips] == [(False, 0), (False, 20), (True, 210)]
    v = vips[2]
    assert (v.BVC_STA, v.VIP_STA, v.EVC_STA, v.seg) == (200, 210, 220, '오목형')
    assert (v.prev_slope, v.next_slope) == (-0.004, 0.001)  # 진입 = 직전 변화점의 기울기
    assert v.vradius == pytest.approx(20 / 0.005)
    assert get_vcurve_lines(vips[1]) == [['VIP', 20.0]]
    assert format_grade(-0.0125) == '-12.5' and format_grade(0.003) == '3'


def _curve_obj():
    return CurveObjectDATA(no=3, curvetype='BC', structure='교량', station=1500, object_index=7,
                           filename='IP3_BC', object_path='curve', offset=(3.0, 0.5))


def _vip_obj():
    return VIPObjectDATA(no=2, vcurve_type='VIP', structure='토공', station=900, object_index=8,
                         filename='VIP2_VIP', object_path='pitch', offset=(3.3, 0.0))


def test_curve_post_text():
    m = CURVEOutputManager('w', 't', OFFSET, 'single', {'main': -1, 'sub': None}, {'main': 0, 'sub': None})
    assert m.create_curve_post_txt([_curve_obj()]) == ['1500,.freeobj 0;7;-3.0;0.5;0;,;IP3_BC-교량\n']
    m = CURVEOutputManager('w', 't', OFFSET, 'double', {'main': 1, 'sub': -1}, {'main': 0, 'sub': 1})
    assert m.create_curve_post_txt([_curve_obj()]) == [
        '1500,.freeobj 0;7;3.0;0.5;180;,;IP3하_BC-교량\n',
        '1500,.freeobj 1;7;-3.0;0.5;0;,;IP3상_BC-교량\n',
    ]


def test_grade_post_text(tmp_path):
    m = GradeOutputManager('w', 't', OFFSET, 'single', {'main': 1, 'sub': None}, {'main': 2, 'sub': None})
    assert m.create_pitch_post_txt([_vip_obj()]) == ['900,.freeobj 2;8;3.3;0.0;180;,;VIP2_VIP-토공\n']
    out = tmp_path / 'idx.txt'
    m.create_pitch_index_txt([_vip_obj()], str(out))
    assert out.read_text(encoding='utf-8') == '.freeobj(8) pitch/VIP2_VIP.csv\n'


@pytest.mark.parametrize('alignment, draws_plate', [('일반철도', False), ('준고속철도', True), ('고속철도', True)])
def test_station_plate_only_for_semi_and_high_speed(alignment, draws_plate, monkeypatch, tmp_path):
    """일반철도 곡선표 오브젝트는 측점 표지판(AI → PNG)을 쓰지 않으므로 만들지 않는다"""
    from curvepost.curveline.curveline import CurveLineProcessor
    from curvepost.train.wrapper import TrainLineProcessorWrapper
    from model.curve.ipdata import IPdata

    drawn, radius_plates = [], []
    monkeypatch.setattr(TrainLineProcessorWrapper, '_draw_station_plate', lambda self, *a: drawn.append(a))
    monkeypatch.setattr('curvepost.spiral_processor.SpiralProcessor.process',
                        lambda self, radius, img, structure: radius_plates.append(img))
    monkeypatch.setattr('curvepost.curveline.output_service.CurveOutputService.copy_and_export',
                        staticmethod(lambda *a, **k: None))

    proc = CurveLineProcessor(str(tmp_path), str(tmp_path), alignment, print)
    ip = IPdata(IPNO=1, radius=600)
    for curvetype in ['SP', 'PC', 'CP', 'PS']:
        proc.process(ip, curvetype, curvetype, '1.000', f'IP1_{curvetype}', f'{curvetype}_토공용', '토공', 80)

    assert len(drawn) == (4 if draws_plate else 0)
    assert radius_plates == ['IP1_SP', 'IP1_PS']  # 반경 표지는 노선 종류와 무관하게 시·종점에만
    assert (proc.trainline.trainprocessor is not None) == draws_plate


@pytest.mark.parametrize('alignment, expected', [
    ('일반철도', ['IP1_SP-토공', 'IP1_PS-토공']),                       # 터널 구간(IP2) 건너뜀
    ('고속철도', ['IP1_SP-토공', 'IP1_PS-토공', 'IP2_BC-터널', 'IP2_EC-터널']),
])
def test_normal_line_has_no_curve_post_in_tunnel(alignment, expected, tmp_path):
    from curvepost.curve_processor import CurveProcessor
    from model.curve.ipdata import IPdata

    class Structures:
        def define_bridge_tunnel_at_station(self, sta):
            return '터널' if 1500 <= sta <= 2100 else '토공'

    logs = []
    proc = CurveProcessor(str(tmp_path), str(tmp_path), 'x/Object/c', alignment,
                          {'토공': (3.3, 0), '교량': (3.0, 0), '터널': (4.5, 0)}, 10, logs.append)
    proc.processor.process = lambda *a, **k: None
    ips = [IPdata(IPNO=1, radius=600), IPdata(IPNO=2, radius=700)]
    # IP1: 토공 구간 SP/PS, IP2: 터널 구간 BC/EC
    lines = {1: [['SP', 1000], ['PS', 1400]], 2: [['BC', 1600], ['EC', 1900]]}
    proc.filter.filter = lambda ipdatas, s, e: [(ip, lines[ip.IPNO]) for ip in ipdatas]

    objs = proc.build(0, 3000, ips, Structures())
    assert [f'{o.filename}-{o.structure}' for o in objs] == expected
    # 인덱스는 건너뛴 오브젝트 없이 연속
    assert [o.object_index for o in objs] == list(range(10, 10 + len(expected)))
    if alignment == '일반철도':
        assert any('터널 구간에 곡선표를 설치하지 않습니다' in m for m in logs)


def test_cant_units():
    from curvepost.curve_util import cant_to_mm, format_cant
    assert cant_to_mm(0.14) == 140      # 곡선 정보 파일: m
    assert cant_to_mm(-0.028) == 28
    assert cant_to_mm(140) == 140       # 노선 파일처럼 mm로 적힌 값
    assert cant_to_mm(0) == 0
    assert format_cant(27.9) == '28' and format_cant(0) == '0'


def test_bve_curve_builder_cant_in_mm():
    from curvepost.bve_curvedata_builder import BVECURVEDATABuilder
    section = [(300.0, 0, 0), (325.0, 2256.63, 0.028), (350.0, 1502, 0.056), (375.0, 800, 0.14),
               (400.0, 800, 0.14), (425.0, 1502, 0.056), (450.0, 0, 0)]
    ips = BVECURVEDATABuilder().build([section])
    assert [ip.cant for ip in ips] == [140]


@pytest.mark.parametrize('alignment', ['준고속철도', '고속철도'])
@pytest.mark.parametrize('curvetype, cant, expected', [('PC', '140', '140'), ('EC', '0', '0'), ('SP', '95', None)])
def test_station_plate_cant_text(alignment, curvetype, cant, expected):
    """AI 템플릿의 고정 'C : 150' 대신 실제 캔트를 쓴다 (캔트 없는 SP/PS 템플릿은 그대로)"""
    from config import CURVE_PATHS
    from curvepost.train.post_data import TrainPostData
    from curvepost.train.train_processor import TrainProcessor
    tp = TrainProcessor(os.path.join(CURVE_PATHS.source_root, alignment), '.')
    doc = tp.process(TrainPostData(curvetype, '12.345', cant, 'x'))
    try:
        words = [w[4] for w in doc[0].get_text('words')]
    finally:
        doc.close()
    assert '150' not in words or expected == '150'
    if expected is None:
        assert 'C' not in words
    else:
        assert expected in words and 'C' in words


@pytest.mark.parametrize('incoming, section, expected', [
    # 계단 1개짜리 짧은 종곡선 (호남고속 6600): 2점도 종곡선
    (-0.003, [(6600, -0.00325), (6625, -0.004)], [[(6600, -0.00325), (6625, -0.004)]]),
    # 종곡선 없이 기울기만 바뀜
    (0.0, [(850, 0.01)], [[(850, 0.01)]]),
    # 급변 후 종곡선 (호남고속 180325): 첫 값이 진입~진출 범위 밖 → 단독 변화점으로 떼어 냄
    (-0.0105, [(180325, -0.014), (180350, -0.013), (180375, -0.012), (180400, -0.011)],
     [[(180325, -0.014)], [(180350, -0.013), (180375, -0.012), (180400, -0.011)]]),
    # 75m 안에 급변이 두 번 (종곡선 아님)
    (0.005, [(1000, -0.004), (1050, 0.003)], [[(1000, -0.004)], [(1050, 0.003)]]),
    # 파일 첫 변화점
    (None, [(0, 0.002), (20, -0.004)], [[(0, 0.002)], [(20, -0.004)]]),
])
def test_split_vertical_curve_sections(incoming, section, expected):
    from gradepost.bve_vipdata_builder import BVEVIPDATABuilder
    assert BVEVIPDATABuilder.split_section(section, incoming) == expected


@pytest.mark.parametrize('station, squeezed', [('1.234', False), ('12.345', False), ('123.456', True)])
def test_station_plate_text_fits(station, squeezed):
    """정수부 3자리 측점도 표지판(850pt) 안에 들어가야 한다 — 높이는 그대로, 가로만 좁힘"""
    from config import CURVE_PATHS
    from curvepost.train.post_data import TrainPostData
    from curvepost.train.text_layout_service import TextLayoutService
    from curvepost.train.train_processor import TrainProcessor, TEXT_SIZE
    tp = TrainProcessor(os.path.join(CURVE_PATHS.source_root, '고속철도'), '.')
    doc = tp.process(TrainPostData('PC', station, '0', 'x'))
    try:
        page = doc[0]
        span = next(sp for b in page.get_text('dict')['blocks'] for ln in b.get('lines', ())
                    for sp in ln['spans'] if sp['text'] == station)
        x0, y0, x1, y1 = span['bbox']
        assert x1 <= TextLayoutService.RIGHT_LIMIT + 1 and x1 <= page.rect.width
        assert y1 - y0 == pytest.approx(TEXT_SIZE * 1.374, rel=0.05)   # 글자 높이 유지
        natural = __import__('fitz').get_text_length(station, fontname='helv', fontsize=TEXT_SIZE)
        assert (x1 - x0 < natural - 1) == squeezed
    finally:
        doc.close()


@pytest.mark.parametrize('incoming, part, ends, radius', [
    # 구간 평균 방식 (호남고속 1075): 첫/마지막 계단이 일부만 진행 → 첫·마지막 측점 그대로
    (0.0, [(1075.0, 0.00023), (1100.0, 0.00117), (1125.0, 0.00211), (1425.0, 0.0143), (1450.0, 0.015)],
     (1075.0, 1450.0), 25000),
    # 점 샘플 방식 (호남고속 153825): 첫 계단이 이미 한 계단 진행 → BVC 는 한 계단 앞
    (-0.025, [(153825.0, -0.024), (153850.0, -0.023), (153875.0, -0.022), (154175.0, -0.010), (154200.0, -0.009)],
     (153800.0, 154200.0), 25000),
    # 점 샘플 + 진출 기울기가 계단 중간 (호남고속 179700: 12.5‰)
    (0.0105, [(179700.0, 0.0095), (179725.0, 0.0085), (179750.0, 0.0075), (179975.0, -0.0015), (180000.0, -0.002)],
     (179675.0, 179987.5), 25000),
    # 첫 계단이 한 계단 넘게 뛴 구간(급변 섞임)은 그대로 둔다
    (-0.002, [(182250.0, -0.014), (182275.0, -0.015), (182300.0, -0.016), (182350.0, -0.018)],
     (182250.0, 182350.0), None),
])
def test_vertical_curve_ends(incoming, part, ends, radius):
    from gradepost.bve_vipdata_builder import BVEVIPDATABuilder
    assert BVEVIPDATABuilder.curve_ends(part, incoming) == pytest.approx(ends)
    if radius:
        vip = BVEVIPDATABuilder._vipdata(1, part, incoming)
        assert vip.vradius == pytest.approx(radius)
        assert vip.VIP_STA == pytest.approx(sum(ends) / 2)
