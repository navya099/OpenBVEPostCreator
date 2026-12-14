"""부품 조립식 템플릿 (assets/<제표>/<노선>/assembly.json + parts/)"""
import os
import re

import pytest

from config import CURVE_PATHS
from infrastructure import assembly
from infrastructure.csvmanager import CSVManager

SEMI = os.path.join(CURVE_PATHS.source_root, '준고속철도')
TEMPLATES = [f'{t}_{s}용' for t in ('SP', 'PC', 'CP', 'PS', 'BC', 'EC') for s in ('토공', '교량', '터널')]


def test_semi_high_speed_curve_uses_parts():
    """준고속 곡선표는 통짜 CSV 없이 부품 조립으로만 만든다"""
    assert set(assembly.load_assembly(SEMI)) == set(TEMPLATES)
    assert not [t for t in TEMPLATES if os.path.exists(os.path.join(SEMI, f'{t}.csv'))]


@pytest.mark.parametrize('template', TEMPLATES)
def test_assembled_template(template):
    lines = CSVManager.template_lines(SEMI, template)
    text = ''.join(lines)
    textures = set(re.findall(r'LoadTexture, ([^,]+),', text))
    sign = template.split('_')[0]
    assert f'{sign}.png' in textures                 # 표지면 자리표시 → 주요점 이름
    assert assembly.SIGN_TEXTURE not in textures
    assert '6000.png' not in textures
    for tex in textures - {f'{sign}.png', 'R.png'}:  # 나머지 텍스처는 에셋에 있어야 한다
        assert os.path.exists(os.path.join(SEMI, tex)), tex
    # 반경판은 곡선 시·종점에만
    assert ('R.png' in textures) == (sign in ('SP', 'PS', 'BC', 'EC'))
    assert text.count('CreateMeshBuilder') >= 2


def test_every_part_is_used():
    used = {e['부품'] for entries in assembly.load_assembly(SEMI).values() for e in entries}
    files = {os.path.relpath(os.path.join(d, f), os.path.join(SEMI, assembly.PARTS_DIR))[:-4].replace(os.sep, '/')
             for d, _, fs in os.walk(os.path.join(SEMI, assembly.PARTS_DIR)) for f in fs}
    assert used == files
    assert {u.split('/')[0] for u in used} == {'기초', '기둥', '표지판'}


def test_translate_and_format():
    lines = ['CreateMeshBuilder,\n', 'AddVertex, 0.1, 0.0, -0.05, 0.0, 1.0, 0.0,\n', 'AddFace, 0, 1, 2,\n']
    out = assembly.translate_lines(lines, [-3.3, 1.2, 0.05])
    assert out[1] == 'AddVertex, -3.2, 1.2, 0.0, 0.0, 1.0, 0.0,\n'
    assert out[0] == lines[0] and out[2] == lines[2]


def test_missing_template_message(tmp_path):
    with pytest.raises(FileNotFoundError, match='assembly.json'):
        CSVManager.template_lines(str(tmp_path), 'SP_토공용')
