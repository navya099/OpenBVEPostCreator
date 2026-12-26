"""구조물 단면: 노선 파일(route.csv)이 세우는 노반·교량·터널 오브젝트를 측점으로 찾아 메시·단면을 준다 (Qt 없음)

- route.csv 의 $Include(파일:측점보정) 를 따라가 .WallL/R·.DikeL/R 정의와 레일별 .wall/.dike 구간을 모은다.
  쓰는 것은 본선(레일 0)과, 복선이면 부본선 레일의 것 — 복선 노반은 .dike 0;-1;… 과 .dike 1;1;… 로 나눠 깔기도 한다.
  부본선의 위치는 측점마다 노선 파일의 .rail 에서 읽고, 없는 구간만 설정한 선로 중심 간격을 쓴다 (sub_place).
- 보조 레일의 레일 오브젝트(.rail 30;0;0;32 처럼 터널·사면을 레일 종류로 깐 것)도 구조물로 읽는다.
  본선·부본선 중심에 놓인 것은 본선의 구조물로 보고 벽·난간 맞춤에 쓴다.
- 승강장(.form 과 .FormL/R·.FormCL/CR)은 두 선로 사이를 채우게 가운데 판(FormC)을 늘이고 줄여 놓는다. 지붕은 읽지 않는다.
- 대피선·건넘선 등 다른 레일은 .rail 의 위치를 읽어 보기(scene_at·scene_parts)와 토공 바닥에만 쓴다.
  터널 벽·교량 난간 맞춤은 옆 노선의 구조물에 끌려가지 않게 본선·부본선 것만 본다.
  .wall·.dike 는 25m 블록마다 놓이고 블록 시작이 오브젝트 원점이다 (중간 측점의 명령은 그 블록 시작부터).
- 노선 파일이 없거나 오브젝트를 못 찾으면 구조물 종류별로 지정한 CSV 를 쓴다.
단면은 메시를 z = 측점 - 블록 시작 에서 자른 선분 [((x, y), (x, y), 텍스처)] — 선로 좌표 (오른쪽 +x, 레일면 0).
"""
import math
import os
import re
from bisect import bisect_right
from dataclasses import dataclass, field, replace

from infrastructure.csvmesh import MeshPart, parse_csv_mesh

BLOCK = 25.0
MIN_WALL_HEIGHT = 2.0      # 이보다 낮은 덩어리(케이블·난간·공동구 등)는 터널 벽으로 보지 않는다
MIN_DECK_WIDTH = 0.15      # 교량: 이보다 가는 덩어리(난간·방음판)는 표지판이 설 자리로 보지 않는다
PARAPET_MAX_WIDTH = 0.8    # 교량: 가장자리 윗면이 이보다 넓으면 턱이 아니라 상판
PARAPET_MIN_STEP = 0.1     # 교량: 턱은 바로 안쪽보다 이만큼은 솟아 있다
DECK_LOWEST = -1.5         # 교량: 레일면에서 이보다 낮은 면(교각 코핑 등)은 상판이 아니다
PLATFORM_TOP = 2.0         # 승강장 오브젝트에서 이 높이까지의 면만 바닥으로 본다 (벽·안내판 윗면 제외)
SCENE_RANGE = 40.0         # 본선에서 이보다 먼 레일은 보기에도 넣지 않는다
ON_TRACK = 0.1             # 보조 레일이 선로 중심에서 이 안이면 그 선로의 구조물로 본다
CUT_MARGIN = 0.5          # 블록 끝면과 겹치는 자리에서는 이만큼 안쪽을 자른다
KINDS = ('wall', 'dike')

_DEFINE = re.compile(r'^(?:structure)?\.(wall|dike)([lr])\s*\(\s*(\d+)\s*\)(?:\.load)?\s*(.+)$', re.I)
_TRACK = re.compile(r'^(?:track)?\.(wall|dike)(end)?\b\s*(.*)$', re.I)
_RAIL = re.compile(r'^(?:track)?\.rail(start|end)?(?=[\s(])\s*(.*)$', re.I)
_FORM_DEFINE = re.compile(r'^(?:structure)?\.form(c?[lr])\s*\(\s*(\d+)\s*\)(?:\.load)?\s*([^\s;].*)$', re.I)
_FORM = re.compile(r'^(?:track)?\.form(?=[\s(])\s*(.*)$', re.I)
_RAIL_DEFINE = re.compile(r'^(?:structure)?\.rail\s*\(\s*(\d+)\s*\)(?:\.load)?\s*([^\s;].*)$', re.I)
_RAIL_TYPE = re.compile(r'^(?:track)?\.railtype(?=[\s(])\s*(.*)$', re.I)
# 레일 종류가 선로인지 오브젝트 이름으로 본다: 노선 제작자들은 사면·트로프·도로도 보조 레일에 태워 깐다
_TRACK_NAME = re.compile(r'궤도|레일|\brail', re.I)
_NOT_TRACK_NAME = re.compile(r'노반|토공|사면|교량|터널|구조물|지형|하천|도로|통신|트로프|전철전력|전차선|grass|road|trough', re.I)
_STRUCTURE_NAME = re.compile(r'노반|토공|사면|교량|터널|구조물|개착|natm|tunnel|bridge', re.I)     # 보조 레일 중 구조물
_INCLUDE = re.compile(r'^\$include\s*\((.*)\)$', re.I)
_NUMBER = re.compile(r'^-?\d+(?:\.\d+)?$')


def _track_object(path: str | None) -> bool | None:
    """레일 종류의 오브젝트가 선로인지. null 은 알 수 없음(None), 처음 보는 이름은 선로로 본다"""
    if path is None:
        return True
    if os.path.splitext(re.split(r'[\\/]', path)[-1])[0].strip().lower() == 'null':
        return None
    return bool(_TRACK_NAME.search(path)) or not _NOT_TRACK_NAME.search(path)


def _is_structure(path: str | None) -> bool:
    return bool(path) and _track_object(path) is False and bool(_STRUCTURE_NAME.search(path))


def read_text(path: str) -> str:
    with open(path, 'rb') as f:
        data = f.read()
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):         # 메모장의 '유니코드' 저장
        return data.decode('utf-16', errors='replace')
    for encoding in ('utf-8-sig', 'cp949'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return data.decode('utf-8', errors='replace')


def _native(path: str) -> str:
    return os.path.normpath(path.strip().replace('\\', os.sep).replace('/', os.sep))


def find_object_roots(route_path: str, target_directory: str = '', chosen: str = '') -> list[str]:
    """BVE Object 폴더 후보: 직접 지정한 폴더(그 안에 Object 가 있으면 그것), 노선 파일에서 위로 올라가며 만나는 Object 폴더 (가까운 것부터), 그다음 대상 폴더 경로 안의 Object"""
    out = []
    if chosen:
        inner = os.path.join(chosen, 'Object')
        out.append(inner if os.path.isdir(inner) else chosen)
    folder = os.path.dirname(os.path.abspath(route_path))
    while True:
        if os.path.isdir(root := os.path.join(folder, 'Object')) and root not in out:
            out.append(root)
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    parts = _native(target_directory).split(os.sep) if target_directory else []
    names = [p.lower() for p in parts]
    if 'object' in names and (root := os.sep.join(parts[:names.index('object') + 1])) not in out:
        out.append(root)
    return out


def find_object_root(route_path: str, target_directory: str = '') -> str:
    return next(iter(find_object_roots(route_path, target_directory)), '')


@dataclass
class RouteStructures:
    """노선 파일에서 읽은 구조물 배치"""
    objects: dict = field(default_factory=dict)      # (wall|dike, l|r, 번호) → Object 폴더 기준 경로
    events: list = field(default_factory=list)       # 레일 0 의 (블록 번호, 종류, (방향, 번호) | None=끝)
    rails: dict = field(default_factory=dict)        # 레일 → ([블록 번호], [(x, y, 끝인지)])
    forms: dict = field(default_factory=dict)        # 블록 번호 → [(기준 레일, 상대 레일 | 'L' | 'R' | None, 승강장 번호)]
    missing: list = field(default_factory=list)      # 못 찾은 $Include 파일

    @classmethod
    def load(cls, route_path: str) -> 'RouteStructures':
        out = cls()
        raw = []
        out._rail_events, out._type_events, out._rail_objects = [], [], {}
        out._read(os.path.abspath(route_path), 0.0, [0.0], raw, ())
        out._set_rails()
        raw.sort(key=lambda e: e[0])                 # 측점 순 (같은 측점은 파일에 나온 순서)
        out._timeline = {}                           # (레일, 종류) → (블록 번호들, 값들)
        for station, rail, kind, value in raw:
            block = math.floor(station / BLOCK + 1e-9)
            if rail == 0:
                out.events.append((block, kind, value))
            blocks, values = out._timeline.setdefault((rail, kind), ([], []))
            blocks.append(block)
            values.append(value)
        return out

    def _read(self, path, offset, position, raw, stack):
        if path in stack:
            return
        try:
            text = read_text(path)
        except OSError:
            self.missing.append(path)
            return
        for line in text.splitlines():
            for expr in line.split(','):
                expr = expr.strip()
                if not expr or expr.startswith(';'):
                    continue
                if _NUMBER.match(expr):
                    position[0] = float(expr) + offset
                    continue
                m = _INCLUDE.match(expr)
                if m:
                    name, _, shift = m[1].split(';')[0].rpartition(':')
                    if not name or not _NUMBER.match(shift.strip()):
                        name, shift = m[1].split(';')[0], '0'
                    self._read(os.path.join(os.path.dirname(path), _native(name)), offset + float(shift),
                               position, raw, stack + (path,))
                    continue
                m = _DEFINE.match(expr)
                if m:
                    self.objects[m[1].lower(), m[2].lower(), int(m[3])] = m[4].split(';')[0].strip()
                    continue
                m = _TRACK.match(expr)
                if m:
                    self._track(m, position[0], raw)
                    continue
                m = _FORM_DEFINE.match(expr)
                if m:
                    self.objects['form', m[1].lower(), int(m[2])] = m[3].split(';')[0].strip()
                    continue
                m = _FORM.match(expr)
                if m:
                    self._form(m, position[0])
                    continue
                m = _RAIL_DEFINE.match(expr)
                if m:
                    self._rail_objects[int(m[1])] = m[2].split(';')[0].strip()
                    continue
                m = _RAIL_TYPE.match(expr)
                if m:
                    args = (m[1].strip().strip('()') + ';').split(';')
                    self._rail_type(position[0], args[0], args[1])
                    continue
                m = _RAIL.match(expr)
                if m:
                    self._rail(m, position[0])

    @staticmethod
    def _track(m, station, raw):
        try:
            args = [int(float(a)) if a.strip() else 0 for a in m[3].strip().strip('()').rstrip(';').split(';')]
        except ValueError:
            return
        args += [0] * (3 - len(args))
        raw.append((station, args[0], m[1].lower(), None if m[2] else (args[1], args[2])))

    def _rail(self, m, station):
        args = [a.strip() for a in m[2].strip().strip('()').split(';')]
        try:
            rail = int(float(args[0]))
            x, y = (float(a) if a else None for a in (args + ['', ''])[1:3])
        except ValueError:
            return
        if rail > 0:
            self._rail_events.append((math.floor(station / BLOCK + 1e-9), rail, (m[1] or '').lower() == 'end', x, y))
            if len(args) > 3 and args[3]:
                self._rail_type(station, args[0], args[3])

    def _form(self, m, station):
        args = [a.strip().upper() for a in m[1].strip().strip('()').split(';')] + [''] * 4
        try:
            other = args[1] if args[1] in ('L', 'R') else int(float(args[1] or 0)) or None
            form = int(float(args[0] or 0)), {-1: 'L', -2: 'R'}.get(other, other), int(float(args[3] or 0))
        except ValueError:
            return
        self.forms.setdefault(math.floor(station / BLOCK + 1e-9), []).append(form)      # 적은 블록에만 놓인다

    def _rail_type(self, station, rail, index):
        try:
            self._type_events.append((math.floor(station / BLOCK + 1e-9), int(float(rail)), int(float(index or 0))))
        except ValueError:
            pass

    def _set_rails(self):
        """레일별 블록 시작 위치. 빈 값은 앞의 값을 잇는다"""
        last = {}
        for block, rail, end, x, y in sorted(self._rail_events, key=lambda e: e[0]):
            px, py = last.get(rail, (0.0, 0.0))
            last[rail] = here = (px if x is None else x, py if y is None else y)
            blocks, values = self.rails.setdefault(rail, ([], []))
            blocks.append(block)
            values.append((*here, end))
        self._type_index = {}                        # 레일 → ([블록 번호], [레일 종류 번호])
        self._types = {}                             # 레일 → ([블록 번호], [선로인지 | None=null])
        for block, rail, index in sorted(self._type_events, key=lambda e: e[0]):
            blocks, values = self._types.setdefault(rail, ([], []))
            blocks.append(block)
            values.append(_track_object(self._rail_objects.get(index)))
            blocks, values = self._type_index.setdefault(rail, ([], []))
            blocks.append(block)
            values.append(index)

    def is_track(self, station: float, rail: int) -> bool:
        """그 블록에서 rail 이 선로인지 (사면·트로프·도로 등을 까는 보조 레일이 아닌지).
        null 은 분기기 오브젝트로 그린 선로일 수도, 끝난 보조 레일일 수도 있어 앞(없으면 뒤)의 종류를 따른다"""
        blocks, values = self._types.get(rail, ((), ()))
        i = bisect_right(blocks, math.floor(station / BLOCK + 1e-9))
        return next((v for v in [*reversed(values[:i]), *values[i:]] if v is not None), True)

    def rails_at(self, station: float) -> dict:
        """그 블록에 있는 레일 → 블록 시작·끝의 위치 (x0, y0, x1, y1), 레일 0 기준"""
        block = math.floor(station / BLOCK + 1e-9)
        out = {}
        for rail, (blocks, values) in self.rails.items():
            i = bisect_right(blocks, block) - 1
            if i < 0 or values[i][2]:
                continue
            x, y, _ = values[i]
            j = bisect_right(blocks, block + 1) - 1
            following = values[i + 1:j + 1]                    # 다음 블록 시작의 값 (같은 블록이 여러 번이면 첫 번째)
            x1, y1 = following[0][:2] if following else (x, y)
            out[rail] = x, y, x1, y1
        return out

    def paths_at(self, station: float, rail: int = 0) -> list[str]:
        """그 측점의 블록에서 rail 에 놓이는 오브젝트 (Object 폴더 기준 경로, null 오브젝트 제외)"""
        block = math.floor(station / BLOCK + 1e-9)
        out = []
        for kind in KINDS:
            blocks, values = self._timeline.get((rail, kind), ((), ()))
            i = bisect_right(blocks, block) - 1
            if i < 0 or values[i] is None:
                continue
            direction, index = values[i]
            for side in ('l', 'r'):
                if direction and (side == 'l') != (direction < 0):      # -1 왼쪽만, 1 오른쪽만, 0 둘 다
                    continue
                path = self.objects.get((kind, side, index))
                if path and os.path.splitext(re.split(r'[\\/]', path)[-1])[0].lower() != 'null':
                    out.append(path)
        blocks, values = self._type_index.get(rail, ((), ()))
        i = bisect_right(blocks, block) - 1
        path = self._rail_objects.get(values[i] if i >= 0 else 0)
        if _is_structure(path) and (rail == 0 or rail in self.rails_at(station)):
            out.append(path)
        return out


def stretch_platform(parts: list[MeshPart], near: float, far: float) -> list[MeshPart]:
    """가운데 판(FormCL/CR)을 상대 선로의 승강장까지 늘인다 — OpenBVE 와 같은 꼭짓점 규칙:
    0·1번(과 4·5번)이 상대 선로 쪽 가장자리, 2·3번(과 6·7번)이 기준 선로 쪽. near·far: 블록 시작·끝에서 상대 선로까지 거리"""
    flat = [v for part in parts for v in part.vertices]
    moved = {}
    if len(flat) >= 4:
        moved = {0: near - flat[3][0], 1: far - flat[2][0]}
    if len(flat) >= 8:
        moved |= {4: near - flat[7][0], 5: near - flat[6][0]}
    out, i = [], 0
    for part in parts:
        out.append(replace(part, vertices=[(moved.get(i + k, v[0]), *v[1:]) for k, v in enumerate(part.vertices)]))
        i += len(part.vertices)
    return out


def cut_mesh(parts: list[MeshPart], z: float) -> list:
    """z 평면으로 자른 선분"""
    out = []
    for part in parts:
        for tri in part.triangles():
            v = [part.vertices[i] for i in tri]
            points = []
            for a, b in ((v[0], v[1]), (v[1], v[2]), (v[2], v[0])):
                if (a[2] - z) * (b[2] - z) < 0:
                    k = (z - a[2]) / (b[2] - a[2])
                    points.append((a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k))
            if len(points) == 2:
                out.append((points[0], points[1], part.texture))
    return out


def track_sides(settings) -> dict:
    """{선로: (설치 방향, 본선 기준 선로 중심 x)} — 설정한 간격. 측점별 실제 위치는 StructureSections.sides_at"""
    direction = settings.track_direction or {}
    sides = {'main': (direction.get('main') or -1, 0.0)}
    if settings.track_mode == 'double':
        side = direction.get('sub') or -sides['main'][0]
        sides['sub'] = (side, side * settings.track_distance)
    return sides


class StructureSections:
    """프로젝트의 구조물 오브젝트 — 노선 파일 우선, 없으면 종류별 지정 CSV"""

    def __init__(self, route_path: str = '', section_paths: dict | None = None, target_directory: str = '',
                 sub_track: tuple[int, float] | None = None, object_root: str = ''):
        """sub_track: 복선 부본선의 (레일 번호, 본선 기준 선로 중심 x)"""
        self.section_paths = section_paths or {}
        self.route = RouteStructures.load(route_path) if route_path else None
        self.object_roots = find_object_roots(route_path, target_directory, object_root) if route_path else []
        self.object_root = next(iter(self.object_roots), '')
        self._files = {}
        self.requested = bool(route_path or any(self.section_paths.values()))   # 단면을 쓰겠다고 지정했는지
        self.tracks = [(0, 0.0)] + ([sub_track] if sub_track and sub_track[0] else [])
        self._meshes = {}
        self._cuts = {}
        self._walls = {}
        self._decks = {}

    @classmethod
    def from_project(cls, project) -> 'StructureSections':
        """프로젝트 입력으로 만든다. 노선 파일을 읽지 못하면 종류별 지정 CSV 만 쓴다 (requested 는 유지)"""
        inputs, settings = project.inputs, project.settings
        sub_track = None
        if settings.track_mode == 'double' and (settings.track_index or {}).get('sub'):
            sub_track = settings.track_index['sub'], track_sides(settings)['sub'][1]
        try:
            sections = cls(inputs.route_path, dict(inputs.section_paths), settings.target_directory, sub_track,
                           inputs.object_root)
            if not (sections.route and sections.route.missing and not sections.route.objects):
                return sections
        except Exception:
            pass
        sections = cls('', dict(inputs.section_paths))
        sections.requested = True
        return sections

    def _mesh(self, path):
        if path not in self._meshes:
            try:
                self._meshes[path] = parse_csv_mesh(read_text(path).splitlines())
            except (OSError, ValueError):
                self._meshes[path] = []
        return self._meshes[path]

    def _full(self, path):
        """오브젝트 파일. 노선 폴더 가까이에 다른 Object 폴더가 끼어 있을 수 있어 파일이 있는 후보를 쓴다"""
        if path not in self._files:
            files = [os.path.join(root, _native(path)) for root in self.object_roots]
            self._files[path] = next((f for f in files if os.path.isfile(f)), files[0])
        return self._files[path]

    def problem(self, path: str) -> str:
        """노선 파일에 적힌 오브젝트를 읽지 못한 까닭 (찾아본 실제 경로를 넣는다)"""
        if not self.object_roots:
            return '노선 파일의 위쪽 폴더에 Object 폴더가 없음 — 입력 패널의 "Object 폴더 지정" 으로 고르세요'
        full = self._full(path)
        try:
            text = read_text(full)
        except FileNotFoundError:
            tried = [os.path.join(root, _native(path)) for root in self.object_roots]
            return '이 경로에 파일이 없음: ' + ' , '.join(tried)
        except OSError as e:
            return f'파일을 열 수 없음 ({e.strerror}): {full}'
        except ValueError as e:
            return f'파일 경로가 잘못됨 ({e}): {full}'
        try:
            if parse_csv_mesh(text.splitlines()):
                return ''
        except ValueError as e:
            return f'파일은 있지만 해석하지 못함 ({e}): {full}'
        words = [line.split(';')[0].split(',')[0].strip() for line in text.splitlines()]
        words = list(dict.fromkeys(w[:30] for w in words if w))[:6]
        return f'파일은 있지만 읽을 수 있는 면이 없음 (들어 있는 명령: {", ".join(words) or "없음"}): {full}'

    def other_rails(self, station: float) -> dict:
        """본선·부본선이 아닌 레일(대피선·건넘선 등) → 블록 시작·끝의 위치 (x0, y0, x1, y1)"""
        used = {rail for rail, _ in self.tracks}          # 부본선은 어디로 가든 자기 선로다
        return {rail: p for rail, p in (self.route.rails_at(station) if self.route else {}).items()
                if rail not in used and min(abs(p[0]), abs(p[2])) <= SCENE_RANGE}

    def sub_place(self, station: float) -> tuple[float, float] | None:
        """그 블록 시작·끝의 부본선 중심 x (본선 기준). 노선 파일에 그 레일이 없으면 None"""
        if len(self.tracks) < 2 or not self.route:
            return None
        place = self.route.rails_at(station).get(self.tracks[1][0])
        return (place[0], place[2]) if place else None

    def sub_center(self, station: float) -> float | None:
        """그 측점의 부본선 중심 x. 노선 파일에 없으면 None"""
        place = self.sub_place(station)
        if place is None:
            return None
        k = station / BLOCK - math.floor(station / BLOCK + 1e-9)
        return round(place[0] + (place[1] - place[0]) * k, 4)

    def sides_at(self, settings, station: float) -> dict:
        """track_sides 를 그 측점의 실제 부본선 위치로"""
        sides = track_sides(settings)
        if 'sub' in sides and (center := self.sub_center(station)) is not None:
            sides['sub'] = (sides['sub'][0], center)
        return sides

    def _track_places(self, station: float) -> list[tuple[int, float, float, float]]:
        """본선·부본선 (레일, 그 측점의 x, 블록 시작 x, 블록 끝 x)"""
        out = [(rail, x, x, x) for rail, x in self.tracks]
        if place := self.sub_place(station):
            out[1] = (self.tracks[1][0], self.sub_center(station), *place)
        return out

    def _own_rails(self, station: float) -> list[tuple[int, float, float, float]]:
        """본선·부본선의 구조물을 놓는 레일 (번호, x, x0, x1): 자기 레일과, 선로 중심에 겹쳐 둔 보조 레일"""
        tracks = self._track_places(station)
        out = list(tracks)
        for rail, (x0, _, x1, _) in self.other_rails(station).items():
            if not self.route.is_track(station, rail):
                near = [t[1:] for t in tracks if max(abs(x0 - t[2]), abs(x1 - t[3])) <= ON_TRACK]
                out += [(rail, *t) for t in near[:1]]
        return out

    def rail_positions(self, station: float) -> dict:
        """다른 선로(보조 레일 제외) → 그 측점의 (x, y)"""
        k = station / BLOCK - math.floor(station / BLOCK + 1e-9)
        return {rail: (x0 + (x1 - x0) * k, y0 + (y1 - y0) * k)
                for rail, (x0, y0, x1, y1) in self.other_rails(station).items() if self.route.is_track(station, rail)}

    def _forms(self, station: float) -> list[tuple]:
        """승강장 오브젝트 (Object 기준 경로, x0, y0, x1, y1, 가운데 판이면 상대 선로까지 (시작, 끝) 거리 | None)"""
        if not self.route:
            return []
        rails = self.route.rails_at(station) | {rail: (x0, 0.0, x1, 0.0) for rail, _, x0, x1 in self._track_places(station)}
        out = []
        for first, second, index in self.route.forms.get(math.floor(station / BLOCK + 1e-9), []):
            here, there = rails.get(first), rails.get(second)
            if here is None or (isinstance(second, int) and there is None):
                continue
            stretch = (there[0] - here[0], there[2] - here[2]) if there else None
            side = ('l' if stretch[0] < 0 else 'r') if stretch else (second or 'L').lower()
            places = [(side, here, None)]
            if second:                                          # 상대 레일을 안 적으면 가장자리만 놓인다
                places.append(('c' + side, here, stretch))
            if there:
                places.append(('r' if side == 'l' else 'l', there, None))
            for name, place, far in places:
                path = self.route.objects.get(('form', name, index))
                if path and os.path.splitext(re.split(r'[\\/]', path)[-1])[0].lower() != 'null':
                    out.append((path, *place, far))
        return out

    def _place_parts(self, forms) -> list[MeshPart]:
        """레일을 따라 비스듬히 놓은 메시. forms: (파일, x0, y0, x1, y1, 늘이기)"""
        out = []
        for path, x0, y0, x1, y1, stretch in forms:
            parts = self._mesh(path)
            for part in stretch_platform(parts, *stretch) if stretch else parts:
                out.append(replace(part, vertices=[
                    (x + x0 + (x1 - x0) * z / BLOCK, y + y0 + (y1 - y0) * z / BLOCK, z) for x, y, z in part.vertices]))
        return out

    def _read_forms(self, station: float) -> list[tuple]:
        if not self.object_root:
            return []
        return [(self._full(f[0]), *f[1:]) for f in self._forms(station) if self._mesh(self._full(f[0]))]

    def platform_parts(self, station: float) -> list[MeshPart]:
        """승강장 메시 (scene_parts 의 맨 뒤에도 들어 있다)"""
        return self._place_parts(self._read_forms(station))

    def platform_at(self, station: float, x: float) -> float | None:
        """x 자리의 승강장 바닥 높이. 승강장이 아니면 None"""
        forms = self._read_forms(station)
        if not forms:
            return None
        z, _ = self._cut_key(station, '')
        key = ('form', tuple(forms), round(z, 3))
        if key not in self._cuts:
            self._cuts[key] = cut_mesh(self._place_parts(forms), z)
        return floor_height(self._cuts[key], x, PLATFORM_TOP)

    def _scene(self, station: float, structure: str) -> list[tuple]:
        """본선·부본선에 다른 레일의 오브젝트와 승강장까지 (파일, x0, y0, x1, y1, 늘이기)"""
        out = [(path, x0, 0.0, x1, 0.0, None) for path, _, x0, x1 in self._placed_rails(station, structure)]
        if self.object_root:
            own = {rail for rail, *_ in self._own_rails(station)}
            for rail, place in self.other_rails(station).items():
                if rail in own:
                    continue
                out += [(self._full(p), *place, None) for p in self.route.paths_at(station, rail) if self._mesh(self._full(p))]
        return out + self._read_forms(station)

    def scene_parts(self, station: float, structure: str) -> list[MeshPart]:
        """보기용: 대피선 등의 구조물까지. 휘어 가는 레일의 오브젝트는 레일을 따라 비스듬히 놓는다"""
        return self._place_parts(self._scene(station, structure))

    def scene_at(self, station: float, structure: str) -> list:
        """scene_parts 의 단면"""
        scene = self._scene(station, structure)
        z, _ = self._cut_key(station, structure)
        key = ('scene', tuple(scene), round(z, 3))
        if key not in self._cuts:
            self._cuts[key] = cut_mesh(self.scene_parts(station, structure), z)
        return self._cuts[key]

    def scene_paths(self, station: float, structure: str) -> list[str]:
        return list(dict.fromkeys(s[0] for s in self._scene(station, structure)))

    def _placed(self, station: float, structure: str) -> list[tuple[str, float]]:
        """쓸 오브젝트 (파일, 그 측점에서 놓이는 레일의 x) — 읽을 수 있는 것만"""
        return [(path, x) for path, x, *_ in self._placed_rails(station, structure)]

    def _placed_rails(self, station: float, structure: str) -> list[tuple[str, float, float, float]]:
        """(파일, x, 블록 시작 x, 블록 끝 x)"""
        if self.route and self.object_root:
            found = [(self._full(p), *place) for rail, *place in self._own_rails(station)
                     for p in self.route.paths_at(station, rail)]
            found = [f for f in found if self._mesh(f[0])]
            if found:
                return found
        path = self.section_paths.get(structure)
        return [(path, 0.0, 0.0, 0.0)] if path and self._mesh(path) else []

    def paths_at(self, station: float, structure: str) -> list[str]:
        """쓸 오브젝트 파일 (있는 것만)"""
        return list(dict.fromkeys(p for p, _ in self._placed(station, structure)))

    def missing_at(self, station: float, scene: bool = False) -> list[str]:
        """노선 파일에는 있는데 읽지 못한 오브젝트 이름 (scene: 대피선 등 다른 레일의 것도)"""
        if not self.route:
            return []
        rails = [rail for rail, *_ in self._own_rails(station)] + (list(self.other_rails(station)) if scene else [])
        names = dict.fromkeys(p for rail in rails for p in self.route.paths_at(station, rail))
        if scene:
            names |= dict.fromkeys(f[0] for f in self._forms(station))
        return [p for p in names if not self.object_root or not self._mesh(self._full(p))]

    def parts_at(self, station: float, structure: str) -> list[MeshPart]:
        return [part if not x else replace(part, vertices=[(v[0] + x, *v[1:]) for v in part.vertices])
                for path, x in self._placed(station, structure) for part in self._mesh(path)]

    def section_at(self, station: float, structure: str) -> list:
        z, key = self._cut_key(station, structure)
        if key not in self._cuts:
            self._cuts[key] = cut_mesh(self.parts_at(station, structure), z)
        return self._cuts[key]

    def _cut_key(self, station, structure):
        z = station - math.floor(station / BLOCK + 1e-9) * BLOCK
        z = min(max(z, CUT_MARGIN), BLOCK - CUT_MARGIN)
        return z, (tuple(self._placed(station, structure)), round(z, 3))

    def walls_at(self, station: float, structure: str) -> list:
        """단면 중 벽·천장으로 볼 선분 (wall_parts)"""
        _, key = self._cut_key(station, structure)
        if key not in self._walls:
            self._walls[key] = wall_parts(self.section_at(station, structure))
        return self._walls[key]

    def scene_walls_at(self, station: float, structure: str) -> list:
        """옆 선로에 놓인 터널까지 넣은 벽 (확폭 구간: 터널 오브젝트가 대피선 레일에만 있다)"""
        z, _ = self._cut_key(station, structure)
        key = ('scene', tuple(self._scene(station, structure)), round(z, 3))
        if key not in self._walls:
            self._walls[key] = wall_parts(self.scene_at(station, structure))
        return self._walls[key]

    def deck_at(self, station: float, structure: str) -> list:
        """단면 중 교량 몸체 (deck_parts)"""
        _, key = self._cut_key(station, structure)
        if key not in self._decks:
            self._decks[key] = deck_parts(self.section_at(station, structure))
        return self._decks[key]


def _pieces(section) -> list[list]:
    """끝점이 이어진 덩어리별 선분 목록"""
    parent = {}

    def root(p):
        parent.setdefault(p, p)
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    def key(point):
        return round(point[0], 2), round(point[1], 2)

    for a, b, _ in section:
        parent[root(key(a))] = root(key(b))
    pieces = {}
    for segment in section:
        pieces.setdefault(root(key(segment[0])), []).append(segment)
    return list(pieces.values())


def _extent(piece, axis: int) -> float:
    values = [p[axis] for a, b, _ in piece for p in (a, b)]
    return max(values) - min(values)


def wall_parts(section) -> list:
    """벽·천장으로 볼 선분만: 이어진 덩어리 중 높이가 MIN_WALL_HEIGHT 이상인 것"""
    return [s for piece in _pieces(section) if _extent(piece, 1) >= MIN_WALL_HEIGHT for s in piece]


def deck_parts(section) -> list:
    """표지판이 설 수 있는 교량 몸체만: 폭이 MIN_DECK_WIDTH 보다 가는 덩어리(난간 파이프·기둥, 방음판, 케이블)는 뺀다"""
    return [s for piece in _pieces(section) if _extent(piece, 0) >= MIN_DECK_WIDTH for s in piece]


def parapet(deck, side: int, center: float = 0.0) -> tuple[float, float, float] | None:
    """교량 가장자리 난간 턱의 (안쪽 거리, 바깥쪽 거리, 윗면 높이) — 거리는 선로 중심 center 기준.
    side 쪽에서 가장 바깥의 평평한 윗면이 PARAPET_MAX_WIDTH 이하이고 바로 안쪽보다 솟아 있을 때만 턱이다
    (넓으면 턱 없는 상판, 솟아 있지 않으면 노반 어깨이므로 None).
    deck: deck_parts 결과. 상판보다 넓은 교각 코핑 등 DECK_LOWEST 아래의 면은 보지 않는다."""
    edges = sorted({round((p[0] - center) * side, 4) for a, b, _ in deck for p in (a, b)} | {0.0}, reverse=True)
    inner = outer = top = inside = None
    for far, near in zip(edges, edges[1:]):
        if near < 0:
            break
        y = floor_height(deck, center + side * (far + near) / 2, math.inf)
        if y is None or y < DECK_LOWEST:
            if top is not None:
                break
            continue
        if top is None:
            outer, top = far, y
        elif abs(y - top) > 0.03:
            inside = y
            break
        inner = near
    if inside is None or inside > top - PARAPET_MIN_STEP or outer - inner > PARAPET_MAX_WIDTH:
        return None
    return inner, outer, top


def ledge(deck, side: int, curb: tuple, width: float, center: float = 0.0) -> float | None:
    """턱(parapet 결과)의 안쪽 면에 바로 붙은 평평한 면(배수구 판·상판)의 높이.
    턱에서 선로 쪽으로 width 만큼 평평하지 않으면(턱 안쪽 면이 비스듬한 교량 등) None"""
    inner, _, top = curb
    if inner <= width:
        return None

    def height(distance):
        return floor_height(deck, center + side * distance, math.inf)

    inside = {round((p[0] - center) * side, 4) for a, b, _ in deck for p in (a, b)}
    edges = [inner] + sorted((e for e in inside if inner - width < e < inner), reverse=True) + [inner - width]
    heights = []
    for far, near in zip(edges, edges[1:]):
        inset = min(0.001, (far - near) / 4)
        heights += [height(far - inset), height(near + inset)]
    if any(h is None or h < DECK_LOWEST for h in heights) or max(heights) - min(heights) > 0.03:
        return None
    return heights[0] if heights[0] <= top - PARAPET_MIN_STEP else None


def railing(section, side: int, curb: tuple, center: float = 0.0) -> float | None:
    """턱(parapet 결과) 위에 있는 난간의 선로 쪽 끝까지 거리. 난간이 없으면 None"""
    inner, outer, top = curb
    near = []
    for piece in _pieces(section):
        if _extent(piece, 0) >= MIN_DECK_WIDTH or max(p[1] for a, b, _ in piece for p in (a, b)) <= top + 0.05:
            continue
        xs = [(p[0] - center) * side for a, b, _ in piece for p in (a, b)]
        if max(xs) > inner and min(xs) < outer:
            near.append(min(xs))
    return min(near) if near else None


def wall_distance(section, side: int, y: float, center: float = 0.0) -> float | None:
    """높이 y 에서 선로 중심(center) → 가장 가까운 면까지 거리 (side: -1 왼쪽, 1 오른쪽)"""
    xs = []
    for (x1, y1), (x2, y2), _ in section:
        if min(y1, y2) <= y <= max(y1, y2) and y1 != y2:
            x = x1 + (x2 - x1) * (y - y1) / (y2 - y1) - center
            if x * side > 0:
                xs.append(abs(x))
    return min(xs) if xs else None



def has_roof(section, center: float = 0.0) -> bool:
    """선로(center) 위가 덮인 단면(터널)인지 — 구간 경계에서 토공 자리에 놓인 터널 단면을 가려낸다"""
    return any(min(a[0], b[0]) <= center <= max(a[0], b[0]) and max(a[1], b[1]) > 3.0 for a, b, _ in section)


def floor_height(section, x: float, below: float) -> float | None:
    """x 자리에서 below 이하로 가장 높은 면의 높이 (표지판 기둥이 설 바닥)"""
    ys = []
    for (x1, y1), (x2, y2), _ in section:
        if min(x1, x2) <= x <= max(x1, x2) and x1 != x2:
            y = y1 + (y2 - y1) * (x - x1) / (x2 - x1)
            if y <= below:
                ys.append(y)
    return max(ys) if ys else None
