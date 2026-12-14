"""코드로 만드는 파라메트릭 부품 (assembly.json 의 ``"생성"``)

y 가 위, z 가 열차 진행 방향. 기둥은 아래 가운데, 판은 판 중심이 원점.
면 방향은 (v1-v0)×(v2-v0) 가 바깥을 향하게 한다 (기존 SketchUp 내보내기와 같은 감김 방향).

기둥::

    {"생성": "기둥", "높이": 1.9, "지름": 0.05}
    선택: "면수" (기본 12), "텍스처" (기본 Metal_Corrogated_Shiny.jpg)

    옆면(텍스처, 둥근 법선)과 위·아래 마구리(흰색) 두 블록.

판 (사각 표지판)::

    {"생성": "판", "폭": 0.3, "높이": 0.2, "두께": 0.056, "앞면": "표지.png"}
    선택: "뒷면" (없으면 옆면 재질), "옆면" (기본 Aluminum.jpg)

    판 중심 (0, 0, 0) 둘레의 직육면체 — 부착 기준점도 이 중심이다.
    앞면은 -z (다가오는 열차 쪽), 뒷면은 +z. 앞·뒷면에는 이미지 한 장을 판 전체에
    붙인다 (그 면을 바라볼 때 왼쪽 위가 텍스처 (0, 0)). 재질마다 블록 하나.
"""
import math

POLE_TEXTURE = 'Metal_Corrogated_Shiny.jpg'
POLE_SIDES = 12
# 텍스처 한 장이 덮는 길이 (m). SketchUp 기본 재질 크기 4인치와 같게 해 기존 기둥과 무늬 밀도를 맞춘다.
TEXTURE_TILE = 0.1016


def _fmt(v: float) -> str:
    text = f'{round(v, 4):.4f}'.rstrip('0').rstrip('.')
    return '0.0' if text in ('-0', '0', '') else (text if '.' in text else text + '.0')


def _vertex(x, y, z, nx, ny, nz) -> str:
    return 'AddVertex, ' + ', '.join(_fmt(v) for v in (x, y, z, nx, ny, nz)) + ',\n'


def pole_lines(height: float, diameter: float, sides: int = POLE_SIDES, texture: str = POLE_TEXTURE) -> list[str]:
    """정N각 기둥 메시 (기준점 = 아래 가운데)"""
    if height <= 0 or diameter <= 0:
        raise ValueError(f'기둥 높이·지름은 0보다 커야 합니다 (높이 {height}, 지름 {diameter})')
    if sides < 3:
        raise ValueError(f'기둥 면수는 3 이상이어야 합니다 ({sides})')
    r = diameter / 2
    angles = [2 * math.pi * i / sides for i in range(sides + 1)]  # 마지막은 텍스처 이음매용 중복 열
    side = 2 * r * math.sin(math.pi / sides)

    lines = [f';기둥 높이 {height} 지름 {diameter} 면수 {sides}\n', 'CreateMeshBuilder,\n']
    for a in angles:  # 열마다 아래·위 두 점, 둥근 법선
        c, s = math.cos(a), math.sin(a)
        lines.append(_vertex(r * c, 0.0, r * s, c, 0.0, s))
        lines.append(_vertex(r * c, height, r * s, c, 0.0, s))
    for i in range(sides):
        b0, t0, b1, t1 = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
        lines.append(f'AddFace, {b0}, {t0}, {t1},\n')
        lines.append(f'AddFace, {t1}, {b1}, {b0},\n')
    lines += [f'LoadTexture, {texture},\n', 'SetColor, 255, 255, 255, 255,\n']
    for i in range(sides + 1):
        u = i * side / TEXTURE_TILE
        lines.append(f'SetTextureCoordinates, {2 * i}, {_fmt(u)}, {_fmt(height / TEXTURE_TILE)},\n')
        lines.append(f'SetTextureCoordinates, {2 * i + 1}, {_fmt(u)}, 0.0,\n')

    lines += ['\n', 'CreateMeshBuilder,\n']  # 마구리: 아래(법선 -y) 0..N-1, 위(법선 +y) N..2N-1
    for y, ny in ((0.0, -1.0), (height, 1.0)):
        for a in angles[:-1]:
            lines.append(_vertex(r * math.cos(a), y, r * math.sin(a), 0.0, ny, 0.0))
    for i in range(1, sides - 1):
        lines.append(f'AddFace, 0, {i}, {i + 1},\n')                              # 아래: 바깥(-y)
        lines.append(f'AddFace, {sides}, {sides + i + 1}, {sides + i},\n')        # 위: 바깥(+y)
    lines += ['SetColor, 255, 255, 255, 255,\n', '\n']
    return lines


PLATE_SIDE = 'Aluminum.jpg'
PLATE_SIDE_TILE = 0.5  # 옆면 재질 한 장이 덮는 길이 (m)


def _quad(corners, normal, uvs):
    """네 꼭짓점 사각형 → (점, 면). 감김은 법선 쪽이 바깥이 되게 맞춘다."""
    c0, c1, c2 = corners[0], corners[1], corners[2]
    a = [c1[k] - c0[k] for k in range(3)]
    b = [c2[k] - c0[k] for k in range(3)]
    n = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    order = (0, 1, 2, 3) if sum(n[k] * normal[k] for k in range(3)) > 0 else (0, 3, 2, 1)
    return [(corners[i], normal, uvs[i]) for i in order]


def plate_lines(width: float, height: float, thickness: float, front: str, back: str | None = None,
                side: str = PLATE_SIDE) -> list[str]:
    """사각 표지판 메시 (판 중심이 원점)"""
    if width <= 0 or height <= 0 or thickness <= 0:
        raise ValueError(f'판 폭·높이·두께는 0보다 커야 합니다 (폭 {width}, 높이 {height}, 두께 {thickness})')
    x, y, z = width / 2, height / 2, thickness / 2
    b = -y  # 아래 가장자리
    image = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]  # 왼쪽 위, 오른쪽 위, 오른쪽 아래, 왼쪽 아래

    def tiled(du, dv):
        return [(0.0, 0.0), (du / PLATE_SIDE_TILE, 0.0), (du / PLATE_SIDE_TILE, dv / PLATE_SIDE_TILE),
                (0.0, dv / PLATE_SIDE_TILE)]

    faces = [  # (재질, 꼭짓점 (보는 쪽에서 왼쪽 위부터 시계 방향), 법선, 텍스처 좌표)
        (front, [(-x, y, -z), (x, y, -z), (x, b, -z), (-x, b, -z)], (0, 0, -1), image),
        (back or side, [(x, y, z), (-x, y, z), (-x, b, z), (x, b, z)], (0, 0, 1),
         image if back else tiled(width, height)),
        (side, [(-x, y, z), (x, y, z), (x, y, -z), (-x, y, -z)], (0, 1, 0), tiled(width, thickness)),
        (side, [(-x, b, -z), (x, b, -z), (x, b, z), (-x, b, z)], (0, -1, 0), tiled(width, thickness)),
        (side, [(x, y, -z), (x, y, z), (x, b, z), (x, b, -z)], (1, 0, 0), tiled(thickness, height)),
        (side, [(-x, y, z), (-x, y, -z), (-x, b, -z), (-x, b, z)], (-1, 0, 0), tiled(thickness, height)),
    ]
    materials = list(dict.fromkeys(m for m, *_ in faces))
    lines = [f';판 폭 {width} 높이 {height} 두께 {thickness}\n']
    for material in materials:
        quads = [_quad(c, n, uv) for m, c, n, uv in faces if m == material]
        lines.append('CreateMeshBuilder,\n')
        for quad in quads:
            for (px, py, pz), (nx, ny, nz), _ in quad:
                lines.append(_vertex(px, py, pz, nx, ny, nz))
        for i in range(len(quads)):
            lines.append(f'AddFace, {4 * i}, {4 * i + 1}, {4 * i + 2}, {4 * i + 3},\n')
        lines += [f'LoadTexture, {material},\n', 'SetColor, 255, 255, 255, 255,\n']
        for i, quad in enumerate(quads):
            for j, (_, _, (u, v)) in enumerate(quad):
                lines.append(f'SetTextureCoordinates, {4 * i + j}, {_fmt(u)}, {_fmt(v)},\n')
        lines.append('\n')
    return lines


GENERATORS = {
    '기둥': lambda e: pole_lines(e['높이'], e['지름'], e.get('면수', POLE_SIDES), e.get('텍스처', POLE_TEXTURE)),
    '판': lambda e: plate_lines(e['폭'], e['높이'], e['두께'], e['앞면'], e.get('뒷면'), e.get('옆면', PLATE_SIDE)),
}


def generate(entry: dict) -> list[str]:
    kind = entry['생성']
    if kind not in GENERATORS:
        raise ValueError(f'생성할 수 없는 부품 종류: {kind} (가능: {", ".join(GENERATORS)})')
    return GENERATORS[kind](entry)
