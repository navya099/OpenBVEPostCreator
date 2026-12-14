"""통짜 템플릿 CSV 도 부착 템플릿 좌표 (원점 = 기둥 아래 가운데, 선로 왼쪽 기준)"""
import os

import pytest

from tools.recenter_templates import Mesh, recenter_file, template_files

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets')
FILES = template_files(ASSETS)


@pytest.mark.parametrize('path', FILES, ids=[os.path.relpath(p, ASSETS) for p in FILES])
def test_template_is_at_pole_origin(path):
    """선로까지 거리(-3.x, 2.x 같은 큰 값)가 템플릿에 없다 — 구조물별 offset 설정이 정한다"""
    result = recenter_file(path)
    if result is None:          # 빈 템플릿
        return
    origin, right, _, baked, moved = result
    assert not moved and not right and not baked, (origin, right, baked)
    box = Mesh(open(path, encoding='utf-8').readlines()).box()
    assert all(abs(c) < 1.0 for c in (*box[0], *box[2]))


CSV = """CreateMeshBuilder,
AddVertex, 2.1, -0.3, 0.0, 0.0, 0.0, -1.0,
AddVertex, 2.2, 1.7, 0.0, 0.0, 0.0, -1.0,
AddVertex, 2.0, 1.7, 0.1, 0.0, 0.0, -1.0,
LoadTexture, Metal_Corrogated_Shiny.jpg,
AddFace, 0, 1, 2,
CreateMeshBuilder,
AddVertex, 1.8, 1.5, 0.0, -1.0, 0.0, 0.0,
AddVertex, 1.8, 1.6, 0.0, -1.0, 0.0, 0.0,
AddFace, 0, 1,
"""


def test_right_side_template_turns_to_left(tmp_path):
    """오른쪽(+x) 기준 템플릿은 기둥 둘레로 180° 돌려 왼쪽 기준이 된다 (선로 쪽 판이 +x 로)"""
    path = tmp_path / 'a.csv'
    path.write_text(CSV, encoding='utf-8')
    origin, right, pole, _, moved = recenter_file(str(path), apply=True)
    assert origin == pytest.approx([2.1, -0.3, 0.05]) and right and pole and moved
    mesh = Mesh(path.read_text(encoding='utf-8').splitlines(True))
    verts = [mesh.vertices[i] for i in sorted(mesh.vertices)]
    assert verts[0] == pytest.approx([0.0, 0.0, 0.05, 0.0, 0.0, 1.0])
    assert verts[3][:4] == pytest.approx([0.3, 1.8, 0.05, 1.0])     # 선로 쪽 판이 +x, 법선도 선로 쪽
    assert recenter_file(str(path))[4] is False                       # 다시 돌려도 그대로


def test_all_transforms_are_baked(tmp_path):
    """끝의 RotateAll/TranslateAll 은 정점에 반영하고 지운다"""
    path = tmp_path / 'b.csv'
    path.write_text(CSV.replace('2.', '-2.').replace('1.8', '-1.8') + 'RotateAll, 0,1,0,180,\nTranslateAll, -6,0,0,\n',
                    encoding='utf-8')
    origin, right, _, baked, _ = recenter_file(str(path), apply=True)
    assert origin == pytest.approx([-3.9, -0.3, -0.05]) and not right and len(baked) == 2
    text = path.read_text(encoding='utf-8').lower()
    assert 'translateall' not in text.split('\n', 1)[1] and 'rotateall' not in text.split('\n', 1)[1]
