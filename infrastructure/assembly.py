"""부품(기초·기둥·표지판) 조립식 오브젝트 템플릿 — 부착점 구조

에셋 폴더 구조 (예: assets/curve/준고속철도)::

    assembly.json          템플릿 이름 → 설치점과 부품 목록
    parts/기초/*.csv        콘크리트 기초, 베이스 플레이트
    (기둥은 파일 없이 "생성": "기둥" + 높이·지름으로 코드 생성 — infrastructure/parametric.py)
    parts/표지판/*.csv      표지면, 반경판, 뒷판, 부속

부품 CSV는 BVE CSV 메시 블록(CreateMeshBuilder …)을 부품 기준점이 원점인 좌표로 담는다.
기준점은 부품 외곽의 (x 가운데, y 맨 아래, z 가운데)다.

부착점 (부품 형상에서 계산, 부품 좌표):
    하단 = (0, 0, 0)               기준점
    상단 = (0, 높이, 0)             높이 = 부품 y 최대

assembly.json 한 템플릿::

    "SP_토공용": {
      "설치점": [-3.463, -1.33, 0.018],
      "부품": [
        {"이름": "기둥", "생성": "기둥", "높이": 1.88, "지름": 0.06, "부착": "설치점", "위치": [0, 0, 0]},
        {"이름": "기초", "부품": "기초/베이스플레이트", "부착": "기둥.하단", "위치": [-0.002, 0.25, -0.001]},
        {"이름": "표지면", "부품": "표지판/표지면_토공_3", "부착": "기둥.상단", "위치": [0.0, -0.49, -0.046]},
        {"이름": "반경판", "부품": "표지판/반경판_교량·토공_1", "부착": "표지면.하단", "위치": [-0.006, 0.21, 0.001]}
      ]
    }

- ``부착``: ``설치점`` 또는 ``<앞에 나온 부품 이름>.<하단|상단>``. 부품 기준점 = 부착점 + ``위치``.
  그래서 기둥 높이를 바꾸면 기둥 상단에 붙은 표지면이, 표지면을 옮기면 표지면에 붙은 반경판·뒷판이 따라간다.
- ``생성``: 부품 파일 대신 코드로 만드는 파라메트릭 부품 (``infrastructure/parametric.py``).
  기둥은 ``{"이름": "기둥", "생성": "기둥", "높이": 1.9, "지름": 0.05}`` (선택: ``면수``, ``텍스처``).
- ``높이`` (선택, 부품 파일): 부품을 세로로 늘이거나 줄여 그 높이로 만든다.
- 표지면 텍스처는 부품에 ``표지.png`` 로 적어 두고, 조립할 때 템플릿의 주요점 이름(SP_토공용 → ``SP.png``)으로
  바꾼다. 그 뒤의 텍스처 치환(``SP.png`` → ``IP3_SP.png`` 등)은 일반 템플릿과 같다.
"""
import json
import os
from dataclasses import dataclass

from infrastructure import parametric

ASSEMBLY_FILE = 'assembly.json'
PARTS_DIR = 'parts'
SIGN_TEXTURE = '표지.png'
ROOT = '설치점'
_DECIMALS = 4


@dataclass
class PlacedPart:
    """조립된 부품 하나 (미리보기 UI 등에서 쓰기 위한 결과)"""
    name: str
    part: str
    origin: tuple       # 기준점의 템플릿 좌표
    scale_y: float      # 세로 배율 (높이 지정 시)
    points: dict        # 부착점 이름 → 템플릿 좌표
    lines: list         # 템플릿 좌표로 옮긴 CSV 줄


def load_assembly(source_directory: str) -> dict:
    path = os.path.join(source_directory, ASSEMBLY_FILE)
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return {k: v for k, v in json.load(f).items() if not k.startswith('_')}


def has_assembly(source_directory: str, template_name: str) -> bool:
    return template_name in load_assembly(source_directory)


def part_path(source_directory: str, part: str) -> str:
    return os.path.join(source_directory, PARTS_DIR, *part.split('/')) + '.csv'


def part_height(lines: list[str]) -> float:
    """부품 높이 (기준점 기준 y 최대)"""
    ys = [float(ln.split(',')[2]) for ln in lines if ln.split(',')[0].strip().lower() == 'addvertex']
    return max(ys) if ys else 0.0


def place(source_directory: str, template_name: str, spec: dict | None = None) -> list[PlacedPart]:
    """템플릿의 부품들을 부착 관계대로 놓는다"""
    if spec is None:
        spec = load_assembly(source_directory).get(template_name)
        if spec is None:
            raise FileNotFoundError(f'{template_name}: 템플릿 CSV도, {ASSEMBLY_FILE} 조립 정보도 없습니다')
    root = tuple(spec[ROOT])
    placed: dict[str, PlacedPart] = {}
    for entry in spec['부품']:
        name = entry['이름']
        if name in placed or name == ROOT:
            raise ValueError(f'{template_name}: 부품 이름 "{name}" 이 겹칩니다')
        attach = _attach_point(template_name, entry['부착'], root, placed)
        origin = tuple(a + d for a, d in zip(attach, entry['위치']))
        if '생성' in entry:  # 파라메트릭 부품: 높이 등 치수로 메시를 만든다
            lines = parametric.generate(entry)
            height = part_height(lines)
            scale_y = 1.0
        else:
            lines = read_lines(part_path(source_directory, entry['부품']))
            height = part_height(lines)
            scale_y = entry['높이'] / height if entry.get('높이') and height else 1.0
        top = height * scale_y
        placed[name] = PlacedPart(
            name=name, part=entry.get('부품') or f"생성:{entry['생성']}", origin=origin, scale_y=scale_y,
            points={'하단': origin, '상단': (origin[0], origin[1] + top, origin[2])},
            lines=transform_lines(lines, origin, scale_y))
    return list(placed.values())


def _attach_point(template_name, ref, root, placed):
    if ref == ROOT:
        return root
    owner, _, point = ref.partition('.')
    if owner not in placed:
        raise ValueError(f'{template_name}: 부착 대상 "{owner}" 이 앞에 없습니다 ({ref})')
    if point not in placed[owner].points:
        raise ValueError(f'{template_name}: 부착점 "{point}" 이 없습니다 (하단/상단)')
    return placed[owner].points[point]


def assemble_lines(source_directory: str, template_name: str) -> list[str]:
    """조립한 템플릿 CSV 내용 (줄 목록, 줄바꿈 포함)"""
    sign_texture = f'{template_name.split("_")[0]}.png'
    lines = [f';{template_name} — {ASSEMBLY_FILE} 로 조립\n']
    for p in place(source_directory, template_name):
        lines.append(f';부품 {p.name}: {p.part}\n')
        for line in p.lines:
            if line.split(',')[0].strip().lower() == 'loadtexture':
                line = line.replace(SIGN_TEXTURE, sign_texture)
            lines.append(line)
    return lines


def read_lines(path: str) -> list[str]:
    with open(path, encoding='utf-8') as f:
        lines = f.readlines()
    if lines and not lines[-1].endswith('\n'):
        lines[-1] += '\n'
    return lines


def transform_lines(lines: list[str], offset, scale_y: float = 1.0) -> list[str]:
    """AddVertex 좌표만 (y 배율 후) offset만큼 옮긴다. 법선 등 나머지는 그대로."""
    dx, dy, dz = offset
    out = []
    for line in lines:
        parts = line.rstrip('\n').split(',')
        if parts[0].strip().lower() == 'addvertex' and len(parts) >= 4:
            x, y, z = (float(parts[i]) for i in (1, 2, 3))
            parts[1:4] = [f' {fmt(v)}' for v in (x + dx, y * scale_y + dy, z + dz)]
            line = ','.join(parts) + '\n'
        out.append(line)
    return out


def translate_lines(lines: list[str], offset) -> list[str]:
    return transform_lines(lines, offset)


def fmt(value: float) -> str:
    """좌표 표기: 소수 4자리까지, 뒤 0 제거"""
    text = f'{round(value, _DECIMALS):.{_DECIMALS}f}'.rstrip('0').rstrip('.')
    return '0.0' if text in ('-0', '0', '') else (text if '.' in text else text + '.0')
