"""표지판 배치 규칙 — 판의 기준점(판 중심)을 어디에, 어느 쪽을 보게 둘지 코드가 정한다

표지판은 파일 템플릿 없이 판 중심이 원점인 사각 판(``parametric.plate_lines``)으로 만든다.
규칙은 판마다 기준점(판 중심이 갈 템플릿 좌표)과 회전만 정하고, 부착은 판 중심을 그 기준점에 놓으면 끝이다.
판의 위·아래 같은 부착점은 쓰지 않는다. 기둥은 기둥 그 자체이고, 규칙이 기둥 높이·지름을 읽어 기준점을 계산한다.
판 크기·이미지는 assembly.json 의 ``"표지판"`` 설정에 둔다.

좌표: x 는 선로 가로(설치점 x < 0 이면 선로 중심은 +x 쪽), y 위, z 열차 진행 방향.
판의 앞면은 -z (다가오는 열차 쪽).

어떤 판을 붙이나 (제표 종류별 규칙, ``PLATE_RULES``)
    곡선표: 위에서부터 [반경판(SP·BC·PS·EC만), 표지면]
      - 표지면: 앞·뒤 모두 표지 이미지 (``표지.png`` → 주요점 이미지)
      - 반경판: 곡선에 들어가는 열차가 보는 면에 R 이미지, 반대 면은 설정의 ``뒷면``
        SP·BC 는 앞면(-z), PS·EC 는 뒷면(+z) — 반대 방향 열차에게는 곡선 시작이다.

어디에 붙이나 (구조물별 규칙, ``MOUNTS``)
    토공 (기둥중앙): 판들을 기둥 축에 가운데 맞춰 기둥 꼭대기부터 아래로 쌓는다. 판 두께는
                    ``두께`` 와 (기둥 지름 + 2×``기둥여유``) 중 큰 값 — 판이 기둥을 감싼다.
    교량 (기둥측면): 쌓는 방식은 같고, 판의 기둥 쪽 끝을 기둥 바깥 면(선로 반대쪽)에 맞춰
                    선로 쪽으로 내민다 (교량 난간 기둥에서 선로 쪽으로 걸친 표지).
    터널 (벽):     설치점 = 벽에 붙은 표지면의 기준점(판 중심). 표지면은 뒷면이 벽에 닿고 선로를 본다.
                    나머지 판(반경판)은 표지면 위 ``벽_반경판_간격`` 에 벽과 직각으로 선로 쪽에 내민다.
                    템플릿의 ``벽기울기``(도) 만큼 표지면 중심을 축으로 전체를 기울인다
                    (위가 선로에서 멀어지는 쪽이 +).
"""
import math
from dataclasses import dataclass

CURVE_ENTRY_SIDE = {'SP': '앞', 'BC': '앞', 'PS': '뒤', 'EC': '뒤'}

MOUNTS = {'토공': '기둥중앙', '교량': '기둥측면', '터널': '벽'}

IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


@dataclass
class Plate:
    name: str
    entry: dict      # parametric.generate 입력 ({"생성": "판", ...})
    origin: tuple    # 기준점: 판 중심이 갈 템플릿 좌표
    matrix: tuple    # 판 좌표 → 템플릿 좌표 회전 (3×3, 행 우선)


def curve_plates(kind: str) -> list[tuple[str, str]]:
    """곡선표 판 목록 (위에서 아래): [(판 이름, 이미지 면 '앞'/'뒤')]"""
    plates = []
    if kind in CURVE_ENTRY_SIDE:
        plates.append(('반경판', CURVE_ENTRY_SIDE[kind]))
    plates.append(('표지면', '앞'))
    return plates


PLATE_RULES = {'곡선표': curve_plates}


def split_template_name(template_name: str) -> tuple[str, str]:
    """SP_토공용 → ('SP', '토공')"""
    kind, _, structure = template_name.partition('_')
    return kind, structure.removesuffix('용')


def mount_of(template_name: str) -> str:
    structure = split_template_name(template_name)[1]
    if structure not in MOUNTS:
        raise ValueError(f'{template_name}: 표지판 설치 규칙이 없는 구조물 ({structure})')
    return MOUNTS[structure]


def toward_track(root) -> int:
    """선로 중심 쪽 x 방향 (+1 / -1)"""
    return 1 if root[0] <= 0 else -1


def plate_spec(config: dict, name: str, mount: str) -> dict:
    """판 설정: '<이름>_<설치방식>' 이 있으면 그것, 없으면 '<이름>'. 벽 설치는 '_벽'."""
    plates = config['판']
    key = f'{name}_벽' if mount == '벽' and f'{name}_벽' in plates else name
    if key not in plates:
        raise ValueError(f'표지판 설정에 판 "{key}" 이 없습니다')
    return plates[key]


def plate_entry(spec: dict, thickness: float, side: str, image_side: str, back: str | None = '설정') -> dict:
    """판 생성 입력. image_side '뒤' 면 이미지를 뒷면에 (앞면에는 설정의 뒷면 재질)."""
    other = spec.get('뒷면') if back == '설정' else back
    front, rear = spec['텍스처'], other
    if image_side == '뒤':
        front, rear = (other or side), spec['텍스처']
    return {'생성': '판', '폭': spec['폭'], '높이': spec['높이'], '두께': thickness,
            '앞면': front, '뒷면': rear, '옆면': side}


def layout(template_name: str, spec: dict, config: dict, pole=None) -> list[Plate]:
    """템플릿의 표지판 판들의 기준점·회전을 규칙대로 정한다.

    pole: 기둥 (설치점 기준 기둥 아래 가운데 좌표, 높이, 지름) 또는 None.
    """
    kind, _ = split_template_name(template_name)
    rule = PLATE_RULES.get(config.get('종류', '곡선표'))
    if rule is None:
        raise ValueError(f'표지판 종류 규칙이 없습니다: {config.get("종류")}')
    plates = rule(kind)
    mount = mount_of(template_name)
    root = tuple(spec['설치점'])
    if mount == '벽':
        return _wall(plates, root, spec.get('벽기울기', 0.0), config, mount)
    if pole is None:
        raise ValueError(f'{template_name}: 기둥 설치 표지인데 기둥이 없습니다')
    return _on_pole(plates, root, pole, config, mount)


def _on_pole(plates, root, pole, config, mount):
    (px, py, pz), height, diameter = pole
    radius = diameter / 2
    thickness = max(config['두께'], diameter + 2 * config.get('기둥여유', 0.0))
    toward = toward_track(root)
    side = config['옆면']
    out = []
    y = py + height  # 기둥 꼭대기부터 아래로 쌓는다
    for name, image_side in plates:
        spec = plate_spec(config, name, mount)
        x = px if mount == '기둥중앙' else px + toward * (spec['폭'] / 2 - radius)
        out.append(Plate(name, plate_entry(spec, thickness, side, image_side), (x, y - spec['높이'] / 2, pz),
                         IDENTITY))
        y -= spec['높이'] + config.get('간격', 0.0)
    return out


def _wall(plates, root, tilt_degrees, config, mount):
    toward = toward_track(root)
    tilt = rotation_z(math.radians(toward * tilt_degrees))
    thickness = config['벽두께']
    side = config['옆면']
    (flat_name, flat_side), flags = plates[-1], plates[:-1]
    # 벽에 붙는 판: 기준점 = 설치점. 앞면(-z)이 선로 쪽을 보게 y축으로 돌린다 (뒷면이 벽).
    sign = plate_spec(config, flat_name, mount)
    face_track = rotation_y(math.radians(-90 * toward))
    out = [Plate(flat_name, plate_entry(sign, thickness, side, flat_side, back=side), root, _mul(tilt, face_track))]
    # 나머지 판: 벽(표지면 중심에서 선로 반대쪽으로 두께/2)과 직각, 벽에서 선로 쪽으로. 아래부터 쌓는다.
    wall_x = -toward * thickness / 2
    y = sign['높이'] / 2 + config['벽_반경판_간격']
    for name, image_side in reversed(flags):
        spec = plate_spec(config, name, mount)
        local = (wall_x + toward * spec['폭'] / 2, y + spec['높이'] / 2, 0.0)
        out.append(Plate(name, plate_entry(spec, thickness, side, image_side), _add(root, _apply(tilt, local)), tilt))
        y += spec['높이'] + config.get('간격', 0.0)
    return out


def rotation_y(angle: float):
    c, s = math.cos(angle), math.sin(angle)
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def rotation_z(angle: float):
    c, s = math.cos(angle), math.sin(angle)
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


def _mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _apply(m, v):
    return tuple(sum(m[i][k] * v[k] for k in range(3)) for i in range(3))


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


apply_matrix = _apply
