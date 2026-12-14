"""코드로 만드는 파라메트릭 부품 (assembly.json 의 ``"생성"``)

기둥::

    {"이름": "기둥", "생성": "기둥", "높이": 1.9, "지름": 0.05}
    선택: "면수" (기본 12), "텍스처" (기본 Metal_Corrogated_Shiny.jpg)

좌표는 부품 기준점(아래 가운데)이 원점, y 가 위. BVE CSV 메시 블록 두 개를 만든다:
옆면(텍스처, 둥근 법선)과 위·아래 마구리(흰색). 면 방향은 (v1-v0)×(v2-v0) 가 바깥을 향하게 한다
(기존 SketchUp 내보내기와 같은 감김 방향).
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


GENERATORS = {
    '기둥': lambda e: pole_lines(e['높이'], e['지름'], e.get('면수', POLE_SIDES), e.get('텍스처', POLE_TEXTURE)),
}


def generate(entry: dict) -> list[str]:
    kind = entry['생성']
    if kind not in GENERATORS:
        raise ValueError(f'생성할 수 없는 부품 종류: {kind} (가능: {", ".join(GENERATORS)})')
    return GENERATORS[kind](entry)
