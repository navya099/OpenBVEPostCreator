"""터널 표지판 설치 높이 (철도설계참고도 KR SD C-14090): 레일면 → 판 아래 끝
거리표 2.0 m, 곡선표 1.5 m, 종곡선표 1.5 m, 기울기표(기울기판) 2.0 m"""
import os

import pytest

from config import CURVE_PATHS, GRADE_PATHS, KM_PATHS
from infrastructure import csvmesh
from infrastructure.csvmanager import CSVManager
from infrastructure.csvmesh import parse_csv_mesh, template_mesh
from infrastructure.mounting import tunnel_lift
from project.project import POINTS

ALIGNMENTS = ('일반철도', '준고속철도', '고속철도', '도시철도')
pytestmark = pytest.mark.skipif(not os.path.isdir(KM_PATHS.source_root), reason='assets 없음')


def _bottom(parts, texture):
    ys = [v[1] for p in parts if p.texture == texture for v in p.vertices]
    return min(ys) if ys else None


@pytest.fixture(autouse=True)
def fresh_cache():
    csvmesh.clear_cache()
    yield
    csvmesh.clear_cache()


@pytest.mark.parametrize('alignment', ALIGNMENTS)
def test_tunnel_sign_heights(alignment):
    for point in POINTS['거리표']:
        assert _bottom(template_mesh('거리표', alignment, f'{point}_터널용'), f'{point}.png') == pytest.approx(2.0)
    for point in POINTS['곡선표']:
        parts = template_mesh('곡선표', alignment, f'{point}_터널용')
        if parts:                          # 일반철도는 터널에 곡선표를 두지 않는다 (빈 템플릿)
            assert _bottom(parts, f'{point}.png') == pytest.approx(1.5)
    for point in POINTS['기울기표']:
        parts = template_mesh('기울기표', alignment, f'{point}_터널용')
        face, grade = _bottom(parts, f'{point}.png'), _bottom(parts, 'VIP_기울기표.png')
        if face is not None:
            assert face == pytest.approx(1.5)                      # 종곡선표
        if grade is not None:
            assert grade == pytest.approx(2.0, abs=0.005)          # 기울기표 (준고속 VIP 는 원래 간격대로 1.997)


def test_other_structures_unchanged():
    for structure in ('토공', '교량'):
        lines = CSVManager._raw_template_lines(os.path.join(CURVE_PATHS.source_root, '준고속철도'), f'SP_{structure}용')
        assert tunnel_lift(lines, f'SP_{structure}용') == 0.0
        assert CSVManager.template_lines(os.path.join(CURVE_PATHS.source_root, '준고속철도'),
                                         f'SP_{structure}용') == lines


def test_exported_csv_lifts_appended_speed_sign(tmp_path):
    """도시철도 곡선표 뒤에 붙는 속도제한표(곡선표 원점 기준)도 같이 올라간다"""
    source = os.path.join(CURVE_PATHS.source_root, '도시철도')
    raw = CSVManager._raw_template_lines(source, 'SP_터널용')
    speed_file = os.path.join(source, '속도제한표-터널용.csv')
    out = CSVManager.copy_and_export_csv('SP_터널용', 'out', source, str(tmp_path), {}, append_files=(speed_file,))
    lines = open(out, encoding='utf-8').readlines()
    assert lines[-1].startswith('TranslateAll, 0, ')
    lifted, original = parse_csv_mesh(lines), parse_csv_mesh(raw + CSVManager._read_lines(speed_file))
    assert _bottom(lifted, 'SP.png') == pytest.approx(1.5)
    lift = 1.5 - _bottom(original, 'SP.png')
    for a, b in zip(lifted, original):                     # 모든 메시가 같은 높이만큼
        assert a.vertices[0][1] - b.vertices[0][1] == pytest.approx(lift)


def test_grade_tunnel_export(tmp_path):
    source = os.path.join(GRADE_PATHS.source_root, '준고속철도')
    out = CSVManager.copy_and_export_csv('VIP_터널용', 'v', source, str(tmp_path),
                                         {'LoadTexture, VIP.png,': 'LoadTexture, VIP1_VIP.png,'})
    parts = parse_csv_mesh(open(out, encoding='utf-8').readlines())
    assert _bottom(parts, 'VIP1_VIP.png') == pytest.approx(1.5)
