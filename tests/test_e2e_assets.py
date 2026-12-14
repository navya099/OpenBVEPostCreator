"""저장소 assets/ 를 사용한 전체 실행 테스트 (노선 4종 × 제표 3종)

생성이 끝까지 완료되는지, 생성된 CSV가 참조하는 텍스처가 모두 대상 폴더에 있는지 확인한다.
"""
import os
import re

import pandas as pd
import pytest
from PIL import Image, ImageFont

from common.generator_factory import GeneratorFactory
from config import ALIGNMENT_TYPES, CURVE_PATHS, GRADE_PATHS, KM_PATHS, GeneratorPaths
from controller.state import AppState

# Windows 전용 폰트(c:/windows/fonts/...)가 없는 환경에서 대신 쓸 한글 폰트
_FALLBACK_FONTS = [
    '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
    '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
    'c:/windows/fonts/malgun.ttf',
]
FALLBACK_FONT = next((f for f in _FALLBACK_FONTS if os.path.exists(f)), None)

# 소스 CSV에서 생성 이미지 이름으로 치환되어야 하는 텍스처
TEMPLATE_PLACEHOLDERS = {'R.png', 'km표.png', 'm표.png'} | {
    f'{t}.png' for t in ['SP', 'PC', 'CP', 'PS', 'BC', 'EC', 'BVC', 'VIP', 'EVC']}

SOURCE_ROOTS = {'거리표': KM_PATHS, '곡선표': CURVE_PATHS, '기울기표': GRADE_PATHS}

pytestmark = [
    pytest.mark.skipif(FALLBACK_FONT is None, reason='한글 폰트 없음'),
    pytest.mark.skipif(not os.path.isdir(KM_PATHS.source_root), reason='assets 없음'),
]


@pytest.fixture
def fallback_font(monkeypatch):
    original = ImageFont.truetype

    def truetype(font, size=10, *args, **kwargs):
        try:
            return original(font, size, *args, **kwargs)
        except OSError:
            return original(FALLBACK_FONT, size)

    monkeypatch.setattr(ImageFont, 'truetype', truetype)


@pytest.fixture(scope='module')
def inputs(tmp_path_factory):
    d = tmp_path_factory.mktemp('inputs')
    excel = d / 'structure.xlsx'
    with pd.ExcelWriter(excel) as w:
        pd.DataFrame([['A교', 1100, 1300, 200]]).to_excel(w, sheet_name='교량', header=False, index=False)
        pd.DataFrame([['B터널', 1500, 2100, 600]]).to_excel(w, sheet_name='터널', header=False, index=False)
    curve = d / 'curve.txt'
    curve.write_text('0,0,0\n1000,-900,60\n1100,-600,80\n1300,-900,60\n1400,0,0\n1600,700,50\n1900,0,0\n')
    pitch = d / 'pitch.txt'
    pitch.write_text('0,0.002\n10,0.002\n1000,0.002\n1010,-0.001\n1020,-0.004\n1700,-0.004\n1710,0.003\n')
    return {'excel': str(excel), '곡선표': str(curve), '기울기표': str(pitch), '거리표': ''}


@pytest.mark.parametrize('alignment', ALIGNMENT_TYPES)
@pytest.mark.parametrize('kind', ['거리표', '곡선표', '기울기표'])
def test_generate_with_assets(kind, alignment, inputs, tmp_path, fallback_font):
    target = tmp_path / 'BVE' / 'Object' / 'post'
    state = AppState(start_station=900, end_station=2200, alignment_type=alignment, posttype=kind,
                     structure_excel_path=inputs['excel'], target_directory=str(target), start_index=100,
                     info_path=inputs[kind],
                     offset={'토공': (3.3, 0), '교량': (3.0, 0), '터널': (4.5, 0)},
                     track_mode='single', track_direction={'main': -1, 'sub': None},
                     track_index={'main': 0, 'sub': None})
    paths = GeneratorPaths(SOURCE_ROOTS[kind].source_root, str(tmp_path / 'work'))
    logs = []
    GeneratorFactory.GENERATORS[kind](state, logs.append, paths).generate()

    assert logs[-1] == '모든 작업이 완료됐습니다.', logs
    files = set(os.listdir(target))
    csvs = [f for f in files if f.endswith('.csv')]
    assert csvs
    for csv in csvs:
        text = (target / csv).read_text(encoding='utf-8')
        for texture in re.findall(r'LoadTexture,\s*([^,]+?)\s*,', text):
            assert texture in files, f'{csv} 가 참조하는 {texture} 없음'
            # 템플릿 자리표시 텍스처가 생성 이미지 이름으로 치환되지 않고 남아 있으면 안 됨
            assert texture not in TEMPLATE_PLACEHOLDERS, f'{csv} 에 템플릿 텍스처 {texture} 가 남아 있음'
    # 결과 폴더에는 CSV/TXT와 CSV가 참조하는 텍스처만 있어야 함
    referenced = set()
    for csv in csvs:
        referenced |= set(re.findall(r'LoadTexture,\s*([^,]+?)\s*,', (target / csv).read_text(encoding='utf-8')))
    assert {f for f in files if not f.endswith(('.csv', '.txt'))} == referenced
    assert not (tmp_path / 'work').exists()


def test_metro_curve_images_are_drawn(inputs, tmp_path, fallback_font):
    """도시철도 곡선표 이미지가 빈 그림이 아니고, 원곡선 시작점(BC/PC)에 속도제한표가 생성되는지"""
    target = tmp_path / 'target'
    state = AppState(start_station=900, end_station=2200, alignment_type='도시철도', posttype='곡선표',
                     structure_excel_path=inputs['excel'], target_directory=str(target), start_index=100,
                     info_path=inputs['곡선표'],
                     offset={'토공': (3.3, 0), '교량': (3.0, 0), '터널': (4.5, 0)},
                     track_mode='single', track_direction={'main': -1, 'sub': None},
                     track_index={'main': 0, 'sub': None})
    logs = []
    GeneratorFactory.GENERATORS['곡선표'](state, logs.append,
                                         GeneratorPaths(CURVE_PATHS.source_root, str(tmp_path / 'w'))).generate()
    assert logs[-1] == '모든 작업이 완료됐습니다.', logs

    for name in ['IP1_SP', 'IP1_PC', 'IP1_CP', 'IP1_PS', 'IP2_BC', 'IP2_EC']:
        img = Image.open(target / f'{name}.png').convert('RGB')
        # 곡선표 글자는 주황색: 템플릿 레이어가 꺼진 채면 테두리선만 남고 주황 픽셀이 없다
        orange = sum(1 for r, g, b in img.getdata() if r > 200 and 80 < g < 200 and b < 100)
        assert orange > 0.02 * img.width * img.height, f'{name}.png 에 곡선표 글자가 없음'
    assert (target / 'IP1_PC_600.png').exists()
    assert (target / 'IP2_BC_700.png').exists()
