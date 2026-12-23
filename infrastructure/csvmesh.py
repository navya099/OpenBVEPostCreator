"""BVE CSV 메시 → 다각형 목록 (뷰포트 미리보기용)

조립식 템플릿(assembly.json)은 CreateMeshBuilder · AddVertex · AddFace · SetColor · LoadTexture 만 쓰지만,
통짜 템플릿을 위해 Translate/Rotate/Scale(+All) 도 처리한다. 텍스처 좌표·법선은 쓰지 않는다.
"""
import math
import os
from dataclasses import dataclass, field

from config import CURVE_PATHS, GRADE_PATHS, KM_PATHS

SOURCE_ROOTS = {'거리표': KM_PATHS.source_root, '곡선표': CURVE_PATHS.source_root, '기울기표': GRADE_PATHS.source_root}


@dataclass
class MeshPart:
    vertices: list = field(default_factory=list)        # [(x, y, z)]
    faces: list = field(default_factory=list)           # [[i, j, k, ...]]
    color: tuple = (200, 200, 200, 255)
    texture: str = ''

    def triangles(self):
        """면을 부채꼴 삼각형으로"""
        for face in self.faces:
            for k in range(1, len(face) - 1):
                yield face[0], face[k], face[k + 1]


def _floats(parts, n, default=0.0):
    out = []
    for i in range(n):
        try:
            out.append(float(parts[i]) if i < len(parts) and parts[i].strip() != '' else default)
        except ValueError:
            out.append(default)
    return out


def _rotate(v, axis, degrees):
    """축-각 회전 (로드리게스)"""
    ax, ay, az = axis
    n = math.sqrt(ax * ax + ay * ay + az * az)
    if n == 0 or degrees == 0:
        return v
    ax, ay, az = ax / n, ay / n, az / n
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    x, y, z = v
    dot = ax * x + ay * y + az * z
    cx, cy, cz = ay * z - az * y, az * x - ax * z, ax * y - ay * x
    return (x * c + cx * s + ax * dot * (1 - c),
            y * c + cy * s + ay * dot * (1 - c),
            z * c + cz * s + az * dot * (1 - c))


def parse_csv_mesh(lines: list[str]) -> list[MeshPart]:
    parts: list[MeshPart] = []
    cur = None

    def apply(fn, all_parts):
        for part in (parts if all_parts else [cur] if cur else []):
            part.vertices = [fn(v) for v in part.vertices]

    for raw in lines:
        line = raw.split(';', 1)[0].strip()
        if not line:
            continue
        p = [x.strip() for x in line.split(',')]
        key = p[0].lower()
        args = p[1:]
        if key == 'createmeshbuilder':
            cur = MeshPart()
            parts.append(cur)
        elif cur is None:
            continue
        elif key == 'addvertex':
            cur.vertices.append(tuple(_floats(args, 3)))
        elif key in ('addface', 'addface2'):
            idx = [int(float(a)) for a in args if a != '']
            if len(idx) >= 3 and all(0 <= i < len(cur.vertices) for i in idx):
                cur.faces.append(idx)
        elif key == 'setcolor':
            r, g, b, a = _floats(args, 4, 255.0)
            cur.color = (int(r), int(g), int(b), int(a))
        elif key == 'loadtexture':
            cur.texture = args[0] if args else ''
        elif key in ('translate', 'translateall'):
            dx, dy, dz = _floats(args, 3)
            apply(lambda v: (v[0] + dx, v[1] + dy, v[2] + dz), key.endswith('all'))
        elif key in ('scale', 'scaleall'):
            sx, sy, sz = _floats(args, 3, 1.0)
            apply(lambda v: (v[0] * sx, v[1] * sy, v[2] * sz), key.endswith('all'))
        elif key in ('rotate', 'rotateall'):
            ax, ay, az, deg = _floats(args, 4)
            apply(lambda v: _rotate(v, (ax, ay, az), deg), key.endswith('all'))
    return [part for part in parts if part.vertices and part.faces]


_cache: dict = {}


def template_mesh(kind: str, alignment_type: str, template: str, pole: float = 0.0) -> list[MeshPart]:
    """표지판 템플릿 메시 (조립식이면 조립 결과). 없으면 빈 목록. 결과는 캐시한다.
    pole: 기둥을 아래로 늘이는 길이"""
    key = (kind, alignment_type, template, pole)
    if key not in _cache:
        from infrastructure.csvmanager import CSVManager
        source = os.path.join(SOURCE_ROOTS[kind], alignment_type)
        try:
            lines = CSVManager.template_lines(source, template, pole)
        except (OSError, KeyError, ValueError):
            lines = []
        _cache[key] = parse_csv_mesh(lines)
    return _cache[key]


def clear_cache():
    _cache.clear()


def bounds(parts: list[MeshPart]):
    """((xmin, xmax), (ymin, ymax), (zmin, zmax)) — 비면 None"""
    vs = [v for p in parts for v in p.vertices]
    if not vs:
        return None
    return tuple((min(v[k] for v in vs), max(v[k] for v in vs)) for k in range(3))
