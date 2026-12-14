"""조립식 오브젝트 템플릿 — 기초는 부품 파일, 기둥·표지판은 코드 생성, 표지판 위치는 규칙

에셋 폴더 구조 (예: assets/curve/준고속철도)::

    assembly.json          표지판 설정 + 템플릿 이름 → 설치점과 부품 목록
    parts/기초/*.csv        콘크리트 기초, 베이스 플레이트
    (기둥: "생성": "기둥" + 높이·지름 — infrastructure/parametric.py)
    (표지판: 사각 판 코드 생성, 위치는 infrastructure/signrules.py 규칙)

부품 CSV는 BVE CSV 메시 블록(CreateMeshBuilder …)을 부품 기준점이 원점인 좌표로 담는다.
기준점은 부품 외곽의 (x 가운데, y 맨 아래, z 가운데)다.

부착점 (기초·기둥, 부품 형상에서 계산, 부품 좌표):
    하단 = (0, 0, 0)               기준점
    상단 = (0, 높이, 0)             높이 = 부품 y 최대
표지판 판은 판 중심이 원점이고 부착점은 ``중심`` 하나 (규칙이 정한 기준점).

assembly.json::

    {
      "표지판": {"종류": "곡선표", "두께": 0.056, ..., "판": {"표지면": {"폭": 0.3, "높이": 0.2, ...}, ...}},
      "템플릿": {
        "SP_토공용": {
          "설치점": [-3.463, -1.33, 0.018],
          "부품": [
            {"이름": "기둥", "생성": "기둥", "높이": 1.88, "지름": 0.06, "부착": "설치점", "위치": [0, 0, 0]},
            {"이름": "기초", "부품": "기초/베이스플레이트", "부착": "기둥.하단", "위치": [-0.002, 0.25, -0.001]}
          ],
          "표지판": [
            {"이름": "반경판", "판": "반경판", "위치": [0.0, 1.73, 0.0], "회전": [0, 0, 0], "두께": 0.066},
            {"이름": "표지면", "판": "표지면", "위치": [0.0, 1.48, 0.0], "회전": [0, 0, 0], "두께": 0.066}
          ]
        },
        "SP_터널용": {"설치점": [-2.798, 1.599, -0.028], "벽기울기": 5.5, "부품": [], "표지판": [...]}
      }
    }

- ``부착``: ``설치점`` 또는 ``<앞에 나온 부품 이름>.<하단|상단>``. 부품 기준점 = 부착점 + ``위치``.
- ``생성``: 부품 파일 대신 코드로 만드는 파라메트릭 부품 (``infrastructure/parametric.py``).
- ``높이`` (선택, 부품 파일): 부품을 세로로 늘이거나 줄여 그 높이로 만든다.
- ``표지판``: 판 배치 데이터 (판마다 ``판`` 설정 이름, 판 중심 ``위치`` (설치점 기준), ``회전`` [x, y, z]°, ``두께``).
  판은 중심이 원점으로 만들어지고, ``attach_plate`` 가 판 중심을 ``설치점 + 위치`` 에 놓고 돌린다. 판끼리·판과 기둥 사이
  부착 관계는 없어 UI 에서 판마다 자유롭게 옮기고 돌릴 수 있다. 목록이 없으면 ``signrules.auto_layout`` 규칙으로 만든다
  (처음 만들 때 이 규칙 결과를 저장해 둔다). 터널은 ``설치점`` 이 벽에 붙은 표지면의 판 중심이다.
- 표지면 텍스처는 ``표지.png`` 로 두고, 조립할 때 템플릿의 주요점 이름(SP_토공용 → ``SP.png``)으로
  바꾼다. 그 뒤의 텍스처 치환(``SP.png`` → ``IP3_SP.png`` 등)은 일반 템플릿과 같다.
"""
import json
import os
from dataclasses import dataclass

from infrastructure import parametric, signrules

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
    rotation: tuple = (0.0, 0.0, 0.0)   # 회전 [x, y, z] (도, 표지판 판)


def _load(source_directory: str) -> dict:
    path = os.path.join(source_directory, ASSEMBLY_FILE)
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def load_assembly(source_directory: str) -> dict:
    """템플릿 이름 → 조립 정보"""
    return _load(source_directory).get('템플릿', {})


def load_sign_config(source_directory: str) -> dict | None:
    """표지판 설정 (판 크기·이미지·규칙 값). 없으면 None (표지판 없음)."""
    return _load(source_directory).get('표지판')


def has_assembly(source_directory: str, template_name: str) -> bool:
    return template_name in load_assembly(source_directory)


def part_path(source_directory: str, part: str) -> str:
    return os.path.join(source_directory, PARTS_DIR, *part.split('/')) + '.csv'


def part_height(lines: list[str]) -> float:
    """부품 높이 (기준점 기준 y 최대)"""
    ys = [float(ln.split(',')[2]) for ln in lines if ln.split(',')[0].strip().lower() == 'addvertex']
    return max(ys) if ys else 0.0


def place(source_directory: str, template_name: str, spec: dict | None = None,
          signs: dict | None = None) -> list[PlacedPart]:
    """템플릿의 부품을 부착 관계대로, 표지판 판을 규칙대로 놓는다.

    spec·signs 를 주면 assembly.json 대신 그것을 쓴다 (미리보기에서 값을 바꿔 볼 때).
    """
    if spec is None:
        spec = load_assembly(source_directory).get(template_name)
        if spec is None:
            raise FileNotFoundError(f'{template_name}: 템플릿 CSV도, {ASSEMBLY_FILE} 조립 정보도 없습니다')
    if signs is None:
        signs = load_sign_config(source_directory)
    root = tuple(spec[ROOT])
    placed: dict[str, PlacedPart] = {}
    for entry in spec['부품']:
        name = entry['이름']
        _check_name(template_name, name, placed)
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
    if signs:
        root = tuple(spec[ROOT])
        for item in sign_layout(template_name, spec, signs):
            _check_name(template_name, item['이름'], placed)
            placed[item['이름']] = attach_plate(signrules.resolve(item, root, signs))
    return list(placed.values())


def sign_layout(template_name: str, spec: dict, signs: dict) -> list[dict]:
    """판 배치 데이터: 템플릿의 "표지판" 목록 (사용자가 고친 값). 없으면 자동 배치 규칙으로 만든다."""
    if '표지판' in spec:
        return spec['표지판']
    return signrules.auto_layout(template_name, spec, signs)


def attach_plate(plate: signrules.Plate) -> PlacedPart:
    """부착기: 판(중심이 원점)을 회전해 판 중심을 기준점에 놓는다"""
    lines = parametric.generate(plate.entry)
    return PlacedPart(name=plate.name, part='생성:판', origin=plate.origin, scale_y=1.0,
                      points={'중심': plate.origin},
                      lines=transform_lines(lines, plate.origin, matrix=plate.matrix), rotation=plate.rotation)


def _check_name(template_name, name, placed):
    if name in placed or name == ROOT:
        raise ValueError(f'{template_name}: 부품 이름 "{name}" 이 겹칩니다')


def _attach_point(template_name, ref, root, placed):
    if ref == ROOT:
        return root
    owner, _, point = ref.partition('.')
    if owner not in placed:
        raise ValueError(f'{template_name}: 부착 대상 "{owner}" 이 앞에 없습니다 ({ref})')
    if point not in placed[owner].points:
        raise ValueError(f'{template_name}: 부착점 "{point}" 이 없습니다 (하단/상단)')
    return placed[owner].points[point]


def install_point(source_directory: str, template_name: str) -> tuple | None:
    """템플릿의 설치점 (선로 기준 좌표). 조립 정보가 없으면 None."""
    spec = load_assembly(source_directory).get(template_name)
    return tuple(spec[ROOT]) if spec else None


def assemble_lines(source_directory: str, template_name: str) -> list[str]:
    """조립한 템플릿 CSV 내용 (줄 목록, 줄바꿈 포함)

    오브젝트 좌표는 설치점 x·y 가 원점이다 (z 는 그대로). 설치점 x·y 는 오브젝트에 넣지 않고
    .freeobj 구문의 x·y 로 놓는다 (``freeobj_placement``).
    """
    root = install_point(source_directory, template_name)
    if root is None:
        raise FileNotFoundError(f'{template_name}: 템플릿 CSV도, {ASSEMBLY_FILE} 조립 정보도 없습니다')
    to_local = (-root[0], -root[1], 0.0)
    sign_texture = f'{template_name.split("_")[0]}.png'
    lines = [f';{template_name} — {ASSEMBLY_FILE} 로 조립. 원점 = 설치점 x·y ({fmt(root[0])}, {fmt(root[1])}), '
             f'.freeobj 의 x·y 로 놓는다\n']
    for p in place(source_directory, template_name):
        lines.append(f';부품 {p.name}: {p.part}\n')
        for line in transform_lines(p.lines, to_local):
            if line.split(',')[0].strip().lower() == 'loadtexture':
                line = line.replace(SIGN_TEXTURE, sign_texture)
            lines.append(line)
    return lines


def freeobj_placement(source_directory: str, template_name: str) -> tuple[float, float] | None:
    """조립 템플릿을 놓을 .freeobj (옆 거리, y). freeobj x = 방향(-1 좌 / 1 우) × 옆 거리.

    템플릿은 선로 왼쪽 기준으로 만든다 (설치점 x < 0) — 옆 거리 = -설치점 x.
    """
    root = install_point(source_directory, template_name)
    return None if root is None else (round(-root[0], _DECIMALS), round(root[1], _DECIMALS))


def read_lines(path: str) -> list[str]:
    with open(path, encoding='utf-8') as f:
        lines = f.readlines()
    if lines and not lines[-1].endswith('\n'):
        lines[-1] += '\n'
    return lines


def transform_lines(lines: list[str], offset, scale_y: float = 1.0, matrix=None) -> list[str]:
    """AddVertex 좌표를 (y 배율 → matrix 회전 →) offset만큼 옮긴다. 법선은 matrix 로만 돌린다."""
    out = []
    for line in lines:
        parts = line.rstrip('\n').split(',')
        if parts[0].strip().lower() == 'addvertex' and len(parts) >= 4:
            x, y, z = (float(parts[i]) for i in (1, 2, 3))
            position = (x, y * scale_y, z)
            if matrix is not None:
                position = signrules.apply_matrix(matrix, position)
                if len(parts) >= 7 and all(parts[i].strip() for i in (4, 5, 6)):
                    normal = signrules.apply_matrix(matrix, tuple(float(parts[i]) for i in (4, 5, 6)))
                    parts[4:7] = [f' {fmt(v)}' for v in normal]
            parts[1:4] = [f' {fmt(v + d)}' for v, d in zip(position, offset)]
            line = ','.join(parts) + '\n'
        out.append(line)
    return out


def translate_lines(lines: list[str], offset) -> list[str]:
    return transform_lines(lines, offset)


def fmt(value: float) -> str:
    """좌표 표기: 소수 4자리까지, 뒤 0 제거"""
    text = f'{round(value, _DECIMALS):.{_DECIMALS}f}'.rstrip('0').rstrip('.')
    return '0.0' if text in ('-0', '0', '') else (text if '.' in text else text + '.0')
