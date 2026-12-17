"""통짜 템플릿 CSV를 기초 부품 + 파라메트릭 기둥 + 규칙 배치 표지판(assembly.json)으로 바꾼다.

사용::

    python tools/split_parts.py assets/curve/준고속철도            # 미리보기
    python tools/split_parts.py assets/curve/준고속철도 --apply    # 부품·조립 정보 쓰고 통짜 CSV 삭제
    python tools/split_parts.py assets/km_post/준고속철도          # 거리표 (km표·m표)도 같은 방식
    python tools/split_parts.py assets/km_post/일반철도            # 일반철도 거리표 (기둥·터널 V 자)
    python tools/split_parts.py assets/pitch/준고속철도            # 기울기표 (BVC·VIP·EVC)

분류 규칙 (SketchUp 에서 내보낸 메시 블록 단위):
- 기초: 콘크리트 텍스처 블록, 그리고 기둥 아래끝 근처(0.45m 이내)에만 있는 블록(베이스 플레이트).
  부품 파일(parts/기초)로 쓴다. 같은 모양(1.5mm 이하 차이)은 하나로 합친다.
- 기둥: 기둥 텍스처(Metal_Corrogated) 블록과, 그 외곽 안에 들어가는 텍스처 없는 블록(마감·캡).
  파일로 쓰지 않고 높이·지름만 뽑아 파라메트릭 기둥(infrastructure/parametric.py)으로 바꾼다.
- 표지판: 나머지 전부. 파일로 쓰지 않는다. 원래 메시에서 사각 판 부분(표지 이미지 면, R 이미지 면)만 골라
  판 크기(폭·높이)를 뽑아 "표지판" 설정에 넣고, 자동 배치 규칙(infrastructure/signrules.py)으로
  템플릿마다 판 배치 데이터("표지판": 판 중심 위치·회전)를 만들어 넣는다.
  템플릿 좌표 원점은 기둥 아래 가운데(터널은 벽에 붙은 표지면의 판 중심)다. 원래 메시의 선로 거리
  (예: x -3.47)는 템플릿에 남기지 않는다 — 구조물별 offset 설정이 .freeobj x·y 로 정한다.
  터널(벽 부착)은 표지 이미지 면에서 표지면 중심(원래 좌표)과 벽기울기를 뽑는다.
  알루미늄 테두리·브래킷·뒷판 장식 등 사각 판이 아닌 부분은 버린다.
- 터널(벽 부착)은 기둥·기초 없이 전부 표지판이다. 거리표 터널은 벽에서 V 자로 내민 양면 판(받침 + 판 두 장)이다.

검증: 기초는 원래와 블록 단위 1.5mm, 기둥은 외곽 5mm, 표지판 판은 원래 이미지 면 외곽과
``SIGN_TOLERANCE`` 안 (규칙 배치라 원래와 조금 다를 수 있어 차이를 출력한다).
"""
import argparse
import glob
import json
import math
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure import assembly, signrules  # noqa: E402

POLE_TEXTURES = ('Metal_Corrogated_Shiny.jpg',)
FOUNDATION_TEXTURES = ('1486698214149_thumb550x550.jpg',)
SIGN_TYPES = ('SP', 'PC', 'CP', 'PS', 'BC', 'EC', 'BVC', 'VIP', 'EVC', 'km표', 'm표')
KM_TYPES = ('km표', 'm표')
GRADE_TYPES = ('BVC', 'VIP', 'EVC')
GRADE_IMAGE = 'VIP_기울기표.png'   # VIP 기울기 값 판 (생성기가 VIP<번호>_VIP_기울기표.png 로 바꾼다)
# 잘못 들어간 자리표시 텍스처 → 바른 이름 (준고속 EC_교량용의 반경판이 6000.png 로 되어 있었다)
TEXTURE_FIXES = {'6000.png': 'R.png'}
GEOMETRY_TOLERANCE = 0.0015
NORMAL_TOLERANCE = 0.01
ROLES = ('기초', '기둥', '표지판')
SIGN_TOLERANCE = 0.15  # 규칙 배치 판 외곽이 원래와 이보다 다르면 잘못 (방향·위치 착오). 작은 차이는 출력만
FOUNDATION_REACH = 0.45  # 기둥 아래끝에서 이 높이 안에만 있는 블록은 기초(베이스 플레이트)
# 규칙 값 기본 (판 크기는 원래 메시에서 뽑는다) — 제표 종류별
SIGN_DEFAULTS = {
    '곡선표': {'종류': '곡선표', '두께': 0.056, '기둥여유': 0.003, '간격': 0.0,
            '벽두께': 0.01, '벽_반경판_간격': 0.3, '옆면': 'Aluminum.jpg'},
    # 터널 V 자: 벽~판 가장자리 간격·판이 벽 법선과 이루는 각은 원래 메시(준고속 km표·m표 터널) 값
    '거리표': {'종류': '거리표', '두께': 0.054, '기둥여유': 0.003, '간격': 0.0,
            '벽두께': 0.01, '벽방식': 'V', '벽_간격': 0.074, 'V각': 30.0, '옆면': 'Aluminum.jpg'},
    # 얇은 판(5mm)을 기둥 앞면에 붙인다. 판 사이·터널 위판 간격은 원래 메시(준고속 기울기표) 값
    '기울기표': {'종류': '기울기표', '두께': 0.005, '기둥방식': '앞면', '기둥_판_간격': 0.0, '간격': 0.01,
             '벽두께': 0.005, '벽_위판_간격': 0.3, '옆면': 'Aluminum.jpg', '벽원점': '벽'},
}
# 판 이름 → (이미지, 반대 면). 반대 면 None 이면 옆면 재질.
PLATE_TEXTURES = {'반경판': ('R.png', 'curve.png'), '반경판_벽': ('R.png', None),
                  '표지면': (assembly.SIGN_TEXTURE, assembly.SIGN_TEXTURE),
                  'km표': (assembly.SIGN_TEXTURE, assembly.SIGN_TEXTURE), 'm표': (assembly.SIGN_TEXTURE, assembly.SIGN_TEXTURE),
                  '기울기판': (GRADE_IMAGE, None), '기울기판_벽': (GRADE_IMAGE, None)}


def sign_kind(names):
    """템플릿 이름들 → 제표 종류 (거리표 / 기울기표 / 곡선표)"""
    if all(n.split('_')[0] in KM_TYPES for n in names):
        return '거리표'
    if all(n.split('_')[0] in GRADE_TYPES for n in names):
        return '기울기표'
    return '곡선표'


class Block:
    def __init__(self, lines):
        self.lines = lines
        self.vertices = []
        self.faces = []
        self.texture = None
        self.color = None
        for line in lines:
            p = [x.strip() for x in line.split(',')]
            key = p[0].lower()
            if key == 'addvertex':
                self.vertices.append([float(x) for x in p[1:7] if x != ''])
            elif key in ('addface', 'addface2'):
                self.faces.append([int(x) for x in p[1:] if x != ''])
            elif key == 'loadtexture':
                self.texture = p[1]
            elif key == 'setcolor':
                self.color = tuple(x for x in p[1:] if x)

    def bbox(self):
        return [(min(v[k] for v in self.vertices), max(v[k] for v in self.vertices)) for k in range(3)]


def parse_blocks(path):
    blocks, cur = [], None
    with open(path, encoding='utf-8') as f:
        for line in f.read().splitlines():
            if line.split(',')[0].strip().lower() == 'createmeshbuilder':
                cur = []
                blocks.append(cur)
            if cur is not None and not line.strip().startswith(';') and line.strip():
                cur.append(line)
    return [Block(b) for b in blocks]


def _sub_block(block, face_ids):
    """블록에서 그 면들만 뽑은 새 블록 (꼭짓점·텍스처 좌표 번호를 다시 매긴다)"""
    used = sorted({i for f in face_ids for i in block.faces[f]})
    index = {old: new for new, old in enumerate(used)}
    lines, vertex, face = [], 0, 0
    for line in block.lines:
        p = [x.strip() for x in line.split(',')]
        key = p[0].lower()
        if key == 'addvertex':
            if vertex in index:
                lines.append(line)
            vertex += 1
        elif key in ('addface', 'addface2'):
            if face in face_ids:
                lines.append(f'{p[0]}, ' + ', '.join(str(index[int(x)]) for x in p[1:] if x) + ',')
            face += 1
        elif key == 'settexturecoordinates':
            if int(p[1]) in index:
                lines.append(f'{p[0]}, {index[int(p[1])]}, ' + ', '.join(x for x in p[2:] if x) + ',')
        else:
            lines.append(line)
    return Block(lines)


def split_base_plate(blocks):
    """기둥 블록에 섞인 바닥 판(교량 앵커 판: 기둥 아래 끝 높이에서 기둥 반지름 밖으로 나간 면)을 떼어
    기초 블록으로 (고속철도 기울기표 교량). 없으면 그대로."""
    poles = [b for b in blocks if b.texture in POLE_TEXTURES and b.vertices]
    if not poles:
        return blocks
    bottom = min(v[1] for b in poles for v in b.vertices)
    shaft = [v for b in poles for v in b.vertices if v[1] > bottom + 0.05]
    if not shaft:
        return blocks
    radius = max(math.hypot(v[0], v[2]) for v in shaft)
    out = []
    for b in blocks:
        if not b.vertices or not (b.texture in POLE_TEXTURES or b.texture is None):
            out.append(b)
            continue
        base = [i for i, f in enumerate(b.faces)
                if all(b.vertices[k][1] <= bottom + 0.001 for k in f)
                and any(math.hypot(b.vertices[k][0], b.vertices[k][2]) > radius + 0.005 for k in f)]
        if not base:
            out.append(b)
            continue
        plate = _sub_block(b, set(base))
        plate.base_plate = True
        rest = [i for i in range(len(b.faces)) if i not in base]
        out.extend([plate, _sub_block(b, set(rest))] if rest else [plate])
    return out


def split_pole_faces(blocks):
    """재질 없는 블록에 기둥 면(기둥 외곽 안)과 표지판 면이 섞여 있으면 둘로 나눈다 (도시철도 거리표:
    판 옆면·브래킷과 기둥 밑면이 한 블록)"""
    poles = [b for b in blocks if b.texture in POLE_TEXTURES and b.vertices
             and b.bbox()[1][1] - b.bbox()[1][0] >= 0.5]
    if not poles:
        return blocks
    radius = max(math.hypot(v[0], v[2]) for b in poles for v in b.vertices) + 0.002
    low = min(b.bbox()[1][0] for b in poles) - 0.01
    high = max(b.bbox()[1][1] for b in poles) + 0.01
    out = []
    for b in blocks:
        if b.texture is not None or not b.vertices or getattr(b, 'base_plate', False):
            out.append(b)
            continue
        inside = {i for i, f in enumerate(b.faces)
                  if all(math.hypot(b.vertices[v][0], b.vertices[v][2]) <= radius
                         and low <= b.vertices[v][1] <= high for v in f)}
        if not inside or len(inside) == len(b.faces):
            out.append(b)
            continue
        out.extend([_sub_block(b, inside), _sub_block(b, set(range(len(b.faces))) - inside)])
    return out


def classify(blocks, wall=False):
    """블록 → 역할(기초/기둥/표지판). 벽 부착(터널)은 전부 표지판."""
    roles = {}
    if wall:
        return {i: '표지판' for i, b in enumerate(blocks) if b.vertices}
    poles = [b for b in blocks if b.texture in POLE_TEXTURES and b.vertices]
    bottom = min((b.bbox()[1][0] for b in poles), default=0.0)
    # 기둥 재질이어도 기둥 아래 끝에서 시작하지 않는 짧은 블록은 표지판 브래킷 (도시철도 거리표)
    brackets = {id(b) for b in poles if b.bbox()[1][0] > bottom + 0.05 and b.bbox()[1][1] - b.bbox()[1][0] < 0.5}
    poles = [b for b in poles if id(b) not in brackets]
    pole_box = None
    if poles:
        boxes = [b.bbox() for b in poles]
        pole_box = [(min(bx[k][0] for bx in boxes), max(bx[k][1] for bx in boxes)) for k in range(3)]
    for i, b in enumerate(blocks):
        if not b.vertices:
            continue
        box = b.bbox()
        if b.texture in FOUNDATION_TEXTURES or getattr(b, 'base_plate', False):
            roles[i] = '기초'
        elif b.texture in POLE_TEXTURES and id(b) not in brackets:
            roles[i] = '기둥'
        elif pole_box and b.texture is None and all(
                pole_box[k][0] - 0.01 <= box[k][0] and box[k][1] <= pole_box[k][1] + 0.01 for k in range(3)):
            roles[i] = '기둥'
        elif pole_box and box[1][1] <= pole_box[1][0] + FOUNDATION_REACH:
            roles[i] = '기초'
        else:
            roles[i] = '표지판'
    return roles


def anchor(blocks):
    """부품 기준점: 외곽의 (x 가운데, y 맨 아래, z 가운데)"""
    verts = [v for b in blocks for v in b.vertices]
    lo = [min(v[k] for v in verts) for k in range(3)]
    hi = [max(v[k] for v in verts) for k in range(3)]
    return [round((lo[0] + hi[0]) / 2, 4), round(lo[1], 4), round((lo[2] + hi[2]) / 2, 4)]


def normalized_lines(block, sign_texture):
    out = []
    for line in block.lines:
        if line.split(',')[0].strip().lower() == 'loadtexture':
            for old, new in TEXTURE_FIXES.items():
                line = line.replace(f' {old},', f' {new},')
            if sign_texture:
                line = line.replace(f' {sign_texture},', f' {assembly.SIGN_TEXTURE},')
        out.append(line)
    return out


class Part:
    def __init__(self, role, blocks, sign_texture, kind=None):
        self.role = role
        self.kind = kind
        self.anchor = anchor(blocks)
        self.blocks = []  # (local vertices, other lines)
        for b in blocks:
            lines = normalized_lines(b, sign_texture)
            local = [[v[k] - self.anchor[k] for k in range(3)] + v[3:] for v in b.vertices]
            self.blocks.append((local, [ln for ln in lines if ln.split(',')[0].strip().lower() != 'addvertex']))
        self.used_by = []
        self.name = None

    def same_shape(self, other):
        if (self.role, self.kind) != (other.role, other.kind) or len(self.blocks) != len(other.blocks):
            return False
        for (va, la), (vb, lb) in zip(self.blocks, other.blocks):
            if len(va) != len(vb) or [_key(x) for x in la] != [_key(x) for x in lb]:
                return False
            for a, b in zip(va, vb):
                if max(abs(a[k] - b[k]) for k in range(3)) > GEOMETRY_TOLERANCE:
                    return False
                if max(abs(a[k] - b[k]) for k in range(3, len(a))) > NORMAL_TOLERANCE:
                    return False
        return True

    def textures(self):
        return sorted({ln.split(',')[1].strip() for _, lines in self.blocks for ln in lines
                       if ln.split(',')[0].strip().lower() == 'loadtexture'})

    def csv_lines(self):
        out = [f';부품 {self.name} — 기준점(x 가운데, y 맨 아래, z 가운데)이 원점\n',
               f';사용: {", ".join(self.used_by)}\n']
        for local, lines in self.blocks:
            out.append('CreateMeshBuilder,\n')
            for v in local:
                out.append('AddVertex, ' + ', '.join(assembly.fmt(x) for x in v) + ',\n')
            out.extend(ln + '\n' for ln in lines if ln.split(',')[0].strip().lower() != 'createmeshbuilder')
            out.append('\n')
        return out


def _key(line):
    return ','.join(x.strip() for x in line.split(',') if x.strip())


def describe(part):
    if part.role == '기초':
        return '콘크리트기초' if any(t in FOUNDATION_TEXTURES for t in part.textures()) else '베이스플레이트'
    height = max(v[1] for local, _ in part.blocks for v in local)
    return f'기둥_{height:.2f}m'


class Template:
    def __init__(self, name, entries, blocks, sign_blocks, sign_texture):
        self.name = name
        self.entries = entries          # [(부품, 기준점 절대좌표)] 기초·기둥
        self.blocks = blocks            # 원래 블록 전부
        self.sign_blocks = sign_blocks  # 표지판으로 분류된 블록
        self.sign_texture = sign_texture

    def plate_blocks(self, name):
        """원래 메시에서 판 이름에 해당하는 이미지 블록 (표지면: 주요점·km표 이미지, 반경판: R)"""
        return self.image_blocks({'표지면': self.sign_texture, '기울기판': GRADE_IMAGE}.get(name, 'R.png'))

    def pole_top(self):
        """원래 메시에서 기둥 꼭대기 y (기둥 부품 기준점 y + 높이)"""
        part, pos = next((p, q) for p, q in self.entries if p.role == '기둥')
        return pos[1] + pole_size(part)[0]

    def image_blocks(self, texture):
        """원래 메시에서 그 이미지(조립용 표지.png 는 이 템플릿의 표지 이미지)를 쓰는 블록"""
        if texture == assembly.SIGN_TEXTURE:
            texture = self.sign_texture
        return [b for b in self.sign_blocks if TEXTURE_FIXES.get(b.texture, b.texture) == texture and b.vertices]


def split(directory):
    templates = {}
    parts = []
    for path in sorted(glob.glob(os.path.join(directory, '*.csv'))):
        name = os.path.basename(path)[:-4]
        if name.split('_')[0] not in SIGN_TYPES:
            continue
        blocks = parse_blocks(path)
        if not any(b.vertices for b in blocks):   # 빈 템플릿 (일반철도 CP·PC): 통짜 CSV 그대로 둔다
            continue
        if signrules.mount_of(name) != '벽':
            blocks = split_pole_faces(split_base_plate(blocks))
        roles = classify(blocks, wall=signrules.mount_of(name) == '벽')
        sign_texture = f'{name.split("_")[0]}.png'
        entries = []
        for role in ('기초', '기둥'):
            mine = [b for i, b in enumerate(blocks) if roles.get(i) == role]
            if not mine:
                continue
            part = Part(role, mine, sign_texture)
            match = next((p for p in parts if p.same_shape(part)), None)
            if match is None:
                parts.append(part)
                match = part
            match.used_by.append(name)
            entries.append((match, anchor(mine)))
        sign_blocks = [b for i, b in enumerate(blocks) if roles.get(i) == '표지판']
        templates[name] = Template(name, entries, blocks, sign_blocks, sign_texture)

    names = {}
    for part in parts:
        base = f'{part.role}/{describe(part)}'
        names[base] = names.get(base, 0) + 1
        part.name = base if names[base] == 1 else f'{base}_{names[base]}'
    # 이름이 겹친 첫 부품에도 번호를 붙인다
    for part in parts:
        if names.get(part.name, 0) > 1:
            part.name = f'{part.name}_1'
    return templates, parts


# ---- 판 형상 (원래 메시의 사각 판 부분) ----

def _faces(blocks):
    """[(단위 법선, 넓이, 꼭짓점들)]"""
    out = []
    for b in blocks:
        for face in b.faces:
            pts = [b.vertices[i][:3] for i in face]
            n = [0.0, 0.0, 0.0]
            for i in range(1, len(pts) - 1):
                a = [pts[i][k] - pts[0][k] for k in range(3)]
                c = [pts[i + 1][k] - pts[0][k] for k in range(3)]
                n[0] += a[1] * c[2] - a[2] * c[1]
                n[1] += a[2] * c[0] - a[0] * c[2]
                n[2] += a[0] * c[1] - a[1] * c[0]
            length = math.sqrt(sum(x * x for x in n))
            if length > 1e-12:
                out.append(([x / length for x in n], length / 2, pts))
    return out


def main_face(blocks):
    """넓이가 가장 큰 방향의 면들 → (넓이 가중 단위 법선, 꼭짓점들)"""
    groups = {}
    for n, area, pts in _faces(blocks):
        axis = max(range(3), key=lambda k: abs(n[k]))
        key = (axis, n[axis] > 0)
        g = groups.setdefault(key, [0.0, [0.0, 0.0, 0.0], []])
        g[0] += area
        g[1] = [g[1][k] + n[k] * area for k in range(3)]
        g[2] += pts
    area, normal, pts = max(groups.values(), key=lambda g: g[0])
    length = math.sqrt(sum(x * x for x in normal))
    return [x / length for x in normal], pts


def plate_size(blocks):
    """판 이미지 면의 (폭, 높이): 면 위에서 가장 작은 외접 사각형 (기울어진 판도 잰다)"""
    normal, pts = main_face(blocks)
    axis = 2 if abs(normal[2]) >= abs(normal[0]) else 0   # 판을 보는 방향
    across = 0 if axis == 2 else 2
    best = None
    for step in range(-150, 151):
        a = math.radians(step / 10)
        us = [p[across] * math.cos(a) + p[1] * math.sin(a) for p in pts]
        vs = [-p[across] * math.sin(a) + p[1] * math.cos(a) for p in pts]
        size = (max(us) - min(us), max(vs) - min(vs))
        if best is None or size[0] * size[1] < best[0] * best[1] - 1e-12:
            best = size
    if axis == 0:  # 벽에 붙은 판: 면 위 가로가 z, 기울기만큼은 y 에 들어 있다
        best = (best[0], best[1])
    return round(best[0], 3), round(best[1], 3)


def wall_mount(template, thickness):
    """터널 벽 부착: 표지 이미지 면 → (원래 메시에서의 원점, 벽기울기°)

    원점은 벽에 붙은 표지면의 기준점(판 중심). 판 앞면 중심이 원래 표지 이미지 면 중심과 같게 하고,
    거기서 면 법선 반대(벽 쪽)로 두께/2 들어간 점이다.
    """
    normal, pts = main_face(template.plate_blocks('표지면'))
    tilt = round(math.degrees(math.atan2(normal[1], abs(normal[0]))), 1)
    centre = [(min(p[k] for p in pts) + max(p[k] for p in pts)) / 2 for k in range(3)]
    return [round(centre[k] - normal[k] * thickness / 2, 4) for k in range(3)], tilt


def flag_mount(blocks, thickness):
    """벽과 직각으로 내민 판(깃발) 이미지 면 → (판 무리의 벽 쪽 끝 가운데, 벽기울기°)

    판 면 위에서 외접 사각형이 가장 작은 각이 기울기. 벽 쪽(x 최소) 끝 가운데에서
    면 법선 반대로 두께/2 들어간 점이 기준점이다.
    """
    normal, pts = main_face(blocks)
    best = None
    for step in range(-150, 151):
        a = math.radians(step / 10)
        us = [p[0] * math.cos(a) + p[1] * math.sin(a) for p in pts]
        vs = [-p[0] * math.sin(a) + p[1] * math.cos(a) for p in pts]
        area = (max(us) - min(us)) * (max(vs) - min(vs))
        if best is None or area < best[0] - 1e-12:
            best = (area, a, min(us), (min(vs) + max(vs)) / 2)
    _, a, u, v = best
    z = sum(p[2] for p in pts) / len(pts) - normal[2] * thickness / 2
    point = [u * math.cos(a) - v * math.sin(a), u * math.sin(a) + v * math.cos(a), z]
    return [round(c, 4) for c in point], round(math.degrees(a), 1)


def sign_config(templates):
    """원래 메시에서 판 크기를 뽑아 표지판 설정을 만든다 (판마다 가장 흔한 크기)

    V 자 표지(거리표: 준고속 터널, 일반철도 기둥·터널)는 V 면 하나의 크기와 V 각·받침 위치를 잰다.
    벽 V 자 판 크기가 기둥 판과 다르면 '<판>_벽' 설정으로 따로 둔다.
    """
    kind = sign_kind(templates)
    sizes = {}
    centred = {}
    above = {}
    v_found = {}
    for t in templates.values():
        mount = signrules.mount_of(t.name)
        for name, key in _plate_names(kind, t.name, mount):
            blocks = t.plate_blocks(name)
            if not blocks:
                continue
            v = v_shape(blocks, t.sign_blocks) if kind == '거리표' else None
            if v:
                v_found.setdefault(mount == '벽', []).append(v)
                key = f'{key}_벽' if mount == '벽' else key
                sizes.setdefault(key, {}).setdefault(v['크기'], []).append(t.name)
                if mount != '벽':
                    top = t.pole_top()
                    above.setdefault(key, []).append((mount, round(_box(blocks)[1][1] - top, 3)))
                continue
            if kind == '거리표' and mount == '벽':
                if _is_flag(t):   # 벽과 직각으로 내민 판 (도시철도)
                    sizes.setdefault(f'{key}_벽', {}).setdefault(plate_size(blocks), []).append(t.name)
                continue
            sizes.setdefault(key, {}).setdefault(plate_size(blocks), []).append(t.name)
            if mount == '기둥측면':   # 교량: 판이 기둥 축 가운데인가
                box = _box(blocks)
                centred.setdefault(key, []).append(abs(box[0][0] + box[0][1]) / 2 < 0.01)
    config = dict(SIGN_DEFAULTS[kind])
    side = _side_material(templates)
    if side:
        config['옆면'] = side
    # 선로면·옆 방식은 기본값(기울기표 앞면)보다 원래 메시를 따른다
    facing = _facing_mount(templates, kind) if config.get('기둥방식') in (None, '앞면') else None
    if facing:   # 판이 기둥의 선로 쪽 면에 붙어 선로를 본다 (도시철도 곡선표)
        config.update(facing)
    side = _side_mount(templates, kind) if config.get('기둥방식') in (None, '앞면') and not facing else None
    if side:   # 판이 기둥 옆에 떨어져 축 평면에 선다 (도시철도 거리표)
        config.update(side)
    front = _front_mount(templates, kind) if '기둥방식' not in config else None
    if front:   # 판이 기둥 축에서 벗어나 기둥 앞·뒤 면에 붙는다 (일반철도 곡선표)
        config.update(front['설정'])
    if config.get('기둥방식') in ('앞면', '선로면', '옆'):
        for t in templates.values():
            if signrules.mount_of(t.name) != '벽':
                for name, key in _plate_names(kind, t.name, signrules.mount_of(t.name)):
                    blocks = t.plate_blocks(name)
                    if blocks:   # 맨 위 판만
                        above.setdefault(key, []).append((signrules.mount_of(t.name), round(_box(blocks)[1][1] - t.pole_top(), 3)))
                        break
    walls = [t for t in templates.values() if signrules.mount_of(t.name) == '벽']
    if True not in v_found:   # 벽 V 자가 아니면 기본값의 V 설정을 뺀다
        if config.get('벽방식') == 'V':
            del config['벽방식']
        if '기둥방식' not in config or config['기둥방식'] != 'V':
            for k in ('벽_간격', 'V각'):
                config.pop(k, None)
    if walls and True not in v_found and all(_is_flag(t) for t in walls):
        config['벽방식'] = '깃발'   # 벽에 붙는 표지면 없이 판만 벽과 직각으로 (일반철도 기울기표 터널)
    if True in v_found:     # 벽 V 자
        config['벽방식'] = 'V'
        config['벽_간격'] = _common(v['간격'] for v in v_found[True])
        config['V각'] = _mean(v['각'] for v in v_found[True])
    if False in v_found:    # 기둥 V 자
        config['기둥방식'] = 'V'
        config['V_뒤'] = _common(-v['뒤'] for v in v_found[False])
        config['V_받침'] = _common(v['간격'] for v in v_found[False])
        config['V각'] = _mean(v['각'] for v in v_found[False])
    config['판'] = {}
    for key in PLATE_TEXTURES:
        for k in (key, f'{key}_벽'):
            if k not in sizes or k in config['판']:
                continue
            (w, h), _ = max(sizes[k].items(), key=lambda kv: len(kv[1]))
            image, back = PLATE_TEXTURES.get(k, PLATE_TEXTURES[key])
            plate = {'폭': w, '높이': h, '텍스처': image}
            if back:
                plate['뒷면'] = back
            if centred.get(k) and all(centred[k]):
                plate['교량_가운데'] = True
            if front and front['가운데'].get(k) and all(front['가운데'][k]):
                plate['가운데'] = True
            if above.get(k):   # 구조물마다 다르면 교량 값은 따로 (일반철도 곡선표)
                common = _common(v for _, v in above[k])
                bridge = [v for m, v in above[k] if m == '기둥측면']
                rest = [v for m, v in above[k] if m != '기둥측면']
                if bridge and rest and _common(bridge) != _common(rest):
                    common = _common(rest)
                    if abs(_common(bridge) - (common if common > 0.005 else 0.0)) > 0.005:
                        plate['교량_기둥위'] = _common(bridge)
                # 음수(기둥 꼭대기보다 아래)는 선로면 방식만 (도시철도 곡선표). 다른 방식은 기둥 머리 캡 높이라 버린다
                if common > 0.005 or (common < -0.005 and config.get('기둥방식') in ('선로면', '옆')):
                    plate['기둥위'] = common
            pole_key = k[:-len('_벽')] if k.endswith('_벽') else k
            if k != pole_key and pole_key in config['판'] and \
                    (config['판'][pole_key]['폭'], config['판'][pole_key]['높이']) == (w, h):
                continue    # 벽 판이 기둥 판과 같은 크기면 따로 두지 않는다
            config['판'][k] = plate
    flipped = _flipped_images(templates, kind)
    for k, plate in config['판'].items():
        if flipped.get(k) and all(flipped[k]):   # 이미지가 규칙과 반대 면 (도시철도 기울기판: 뒤 +z)
            plate['뒤집기'] = True
    if v_found:
        body = _common(v['받침재질'] for vs in v_found.values() for v in vs)
        first = next(p for p in config['판'].values())
        config['판']['받침'] = {'폭': first['폭'], '높이': first['높이'], '텍스처': body, '뒷면': body}
    return config, sizes


def _side_material(templates):
    """판 옆면 재질: 원래 표지판 블록에 Aluminum.jpg 가 있으면 None (기본값), 없으면 이미지가 아닌 가장 흔한 텍스처"""
    textures = [b.texture for t in templates.values() for b in t.sign_blocks if b.texture and b.vertices]
    images = {t.sign_texture for t in templates.values()} | set(IMAGE_LABELS)
    if not textures or 'Aluminum.jpg' in textures:
        return None
    others = [x for x in textures if x not in images]
    return _common(others) if others else None


def _flipped_images(templates, kind):
    """{판 설정 이름: [이미지가 규칙이 정한 면(앞 -z / 뒤 +z)의 반대인가]} — 한쪽 면에만 이미지가 있는 판만"""
    out = {}
    for t in templates.values():
        mount = signrules.mount_of(t.name)
        sides = {name: side for name, _, side in signrules.PLATE_RULES[kind](t.name.split('_')[0])}
        for name, key in _plate_names(kind, t.name, mount):
            blocks = t.plate_blocks(name)
            if not blocks or name not in sides:
                continue
            signs = {n[2] > 0 for n, _, _ in _faces(blocks) if abs(n[2]) > 0.9}
            if len(signs) != 1:
                continue
            out.setdefault(key, []).append(signs.pop() != (sides[name] == '뒤'))
    return out


def _is_flag(template):
    """터널 템플릿에서 벽에 붙는 표지면이 없거나, 표지면이 벽과 직각(법선이 z)인가"""
    blocks = template.plate_blocks('표지면')
    return not blocks or abs(main_face(blocks)[0][2]) > 0.9


def _facing_mount(templates, kind):
    """기둥 판 이미지가 모두 선로(+x)를 보면 → {기둥방식 '선로면', 두께 = 이미지 면 - 기둥 면}, 아니면 None
    (도시철도 곡선표: 기둥의 선로 쪽 면에 붙은 판)"""
    thick = []
    for t in templates.values():
        mount = signrules.mount_of(t.name)
        if mount == '벽':
            continue
        part, _ = next((p, q) for p, q in t.entries if p.role == '기둥')
        radius = pole_size(part)[1] / 2
        for name, _ in _plate_names(kind, t.name, mount):
            blocks = t.plate_blocks(name)
            if not blocks:
                continue
            normal, pts = main_face(blocks)
            if normal[0] < 0.9:
                return None
            thick.append(round(max(p[0] for p in pts) - radius, 3))
    if not thick:
        return None
    return {'기둥방식': '선로면', '두께': max(0.005, _common(thick))}


def _side_mount(templates, kind):
    """기둥 판이 모두 기둥 축 평면에서 기둥 옆(선로 쪽)에 떨어져 서 있으면 그 치수, 아니면 None
    → {기둥방식 '옆', 두께, 기둥_판_간격}"""
    thick, gaps = [], []
    for t in templates.values():
        mount = signrules.mount_of(t.name)
        if mount == '벽':
            continue
        part, _ = next((p, q) for p, q in t.entries if p.role == '기둥')
        radius = pole_size(part)[1] / 2
        for name, _ in _plate_names(kind, t.name, mount):
            blocks = t.plate_blocks(name)
            if not blocks:
                continue
            normal, _ = main_face(blocks)
            box = _box(blocks)
            if abs(normal[2]) < 0.9 or box[0][0] < radius - 0.005:   # 기둥 면에 닿은 판까지 (도시철도 기울기판)
                return None
            thick.append(round(box[2][1] - box[2][0], 3))
            gaps.append(max(0.0, round(box[0][0] - radius, 3)))
    if not thick:
        return None
    out = {'기둥방식': '옆', '기둥_판_간격': _common(gaps)}
    if _common(thick) > 0:   # 앞·뒤 모두 이미지일 때만 두께를 잰다 (한쪽 이미지면 기본값)
        out['두께'] = _common(thick)
    return out


def _front_mount(templates, kind):
    """기둥 표지판이 모두 기둥 축에서 벗어나 기둥 앞·뒤 면에 붙어 있으면 그 치수, 아니면 None
    → {'설정': {기둥방식, 두께, 기둥_판_간격}, '가운데': {판 설정 이름: [판이 기둥 가운데인가]}}"""
    thick, gaps, centred = [], [], {}
    for t in templates.values():
        mount = signrules.mount_of(t.name)
        if mount == '벽':
            continue
        part, _ = next((p, q) for p, q in t.entries if p.role == '기둥')
        radius = pole_size(part)[1] / 2
        box = _box([b for b in t.sign_blocks if b.vertices])
        near = min(abs(box[2][0]), abs(box[2][1]))
        if box[2][0] < 0 < box[2][1]:    # 판이 기둥 축을 지난다 → 기둥을 감싸는 방식
            return None
        thick.append(round(box[2][1] - box[2][0], 3))
        gaps.append(round(near - radius, 3))
        for name, key in _plate_names(kind, t.name, mount):
            blocks = t.plate_blocks(name)
            if blocks:
                b = _box(blocks)
                # 기둥 축이 선로 쪽으로 내민 위치(판 끝 = 기둥 뒷면)보다 가깝다 → 가운데 (고속 곡선표는 13mm 어긋남)
                centre, out = (b[0][0] + b[0][1]) / 2, (b[0][1] - b[0][0]) / 2 - radius
                centred.setdefault(key, []).append(abs(centre) < abs(abs(centre) - out))
    if not thick:
        return None
    return {'설정': {'기둥방식': '앞면', '두께': _common(thick), '기둥_판_간격': max(0.0, _common(gaps))},
            '가운데': centred}


def _mean(values, digits=1):
    values = list(values)
    return round(sum(values) / len(values), digits)


def _common(values):
    """가장 흔한 값"""
    values = list(values)
    return max(set(values), key=values.count)


def v_shape(image_blocks, sign_blocks):
    """V 자(삼각기둥) 표지면이면 치수, 아니면 None.

    이미지 면 중 넓이가 큰 두 방향(법선 x 가 0.2 넘고 z 부호가 반대)이 V 의 두 면이다.
    → {'크기': (폭, 높이), '각': 면과 받침 법선 사이 각°, '뒤': 받침 뒷면 x, '간격': 받침 두께(V 가장자리 x - 뒤),
       '받침재질': 이미지가 아닌 표지판 블록 중 가장 큰 것의 텍스처}
    """
    groups = {}
    for n, area, pts in _faces(image_blocks):
        key = tuple(round(c, 2) for c in n)
        g = groups.setdefault(key, [0.0, [], [0.0, 0.0, 0.0]])
        g[0] += area
        g[1] += pts
        g[2] = [g[2][k] + n[k] * area for k in range(3)]   # 넓이 가중 법선 (반올림 전)
    faces = [(g[2], g[:2]) for key, g in groups.items() if abs(key[0]) > 0.2]
    front = [f for f in faces if f[0][2] < 0]
    back = [f for f in faces if f[0][2] > 0]
    if not front or not back:
        return None
    n, (_, pts) = max(front, key=lambda f: f[1][0])
    xs = [p[0] for p in pts]
    edge = min(pts, key=lambda p: p[0]), max(pts, key=lambda p: p[0])
    width = math.hypot(edge[1][0] - edge[0][0], edge[1][2] - edge[0][2])
    height = max(p[1] for p in pts) - min(p[1] for p in pts)
    others = [b for b in sign_blocks if b not in image_blocks and b.vertices]
    back_x = min(v[0] for b in others + list(image_blocks) for v in b.vertices)
    body = max(others, key=lambda b: len(b.vertices)).texture if others else 'Aluminum.jpg'
    return {'크기': (round(width, 3), round(height, 3)),
            '각': math.degrees(math.atan2(abs(n[0]), abs(n[2]))),
            '뒤': round(back_x, 3), '간격': round(min(xs) - back_x, 3), '받침재질': body}


def _plate_names(kind, template_name, mount):
    """[(원래 메시의 판 이름, 판 설정 이름)]"""
    if kind == '거리표':
        return [('표지면', template_name.split('_')[0])]
    names = ('기울기판', '표지면') if kind == '기울기표' else ('반경판', '표지면')
    return [(name, f'{name}_벽' if mount == '벽' and name != '표지면' else name) for name in names]


def build_spec(template, config):
    """→ (조립 정보, 원래 메시에서의 원점 위치)

    기둥이 있으면 기둥 하단이 원점, 기초는 기둥.하단. 기둥이 없으면(터널 벽부착) 표지 이미지 면에서
    표지면 중심(원점)·벽기울기를 뽑는다. 원래 위치는 검증에만 쓰고 템플릿에는 넣지 않는다.
    표지판은 자동 배치 규칙(signrules.auto_layout)으로 판 배치 데이터를 만들어 넣는다 (이후 UI 에서 자유롭게 고침).
    """
    spec, anchor = _base_spec(template, config)
    spec['표지판'] = signrules.auto_layout(template.name, spec, config)
    return spec, anchor


def _base_spec(template, config):
    by_role = {part.role: (part, pos) for part, pos in template.entries}
    if '기둥' not in by_role:
        if config.get('벽방식') == 'V':   # 원점 = 벽 (x 최소) 위 외곽 가운데 높이
            box = _box([b for b in template.blocks if b.vertices])
            return {'부품': []}, [box[0][0], (box[1][0] + box[1][1]) / 2, (box[2][0] + box[2][1]) / 2]
        if config.get('벽방식') == '깃발':   # 원점 = 벽 위 외곽 가운데, 판 무리의 벽 쪽 끝은 표지면위치
            box = _box([b for b in template.blocks if b.vertices])
            wall = [box[0][0], (box[1][0] + box[1][1]) / 2, (box[2][0] + box[2][1]) / 2]
            name = next(n for n, _ in _plate_names(config['종류'], template.name, '벽')
                        if template.plate_blocks(n))
            root, tilt = flag_mount(template.plate_blocks(name), config['벽두께'])
            return {'벽기울기': tilt, '표지면위치': [round(r - w, 4) for r, w in zip(root, wall)], '부품': []}, wall
        root, tilt = wall_mount(template, config['벽두께'])
        if config.get('벽원점') == '벽':   # 원점 = 벽 (x 최소) 위 외곽 가운데, 표지면 중심은 표지면위치
            box = _box([b for b in template.blocks if b.vertices])
            wall = [box[0][0], (box[1][0] + box[1][1]) / 2, (box[2][0] + box[2][1]) / 2]
            return {'벽기울기': tilt, '표지면위치': [round(r - w, 4) for r, w in zip(root, wall)], '부품': []}, wall
        return {'벽기울기': tilt, '부품': []}, root
    pole, root = by_role['기둥']
    height, diameter = pole_size(pole)
    out = [{'이름': '기둥', '생성': '기둥', '높이': height, '지름': diameter, '부착': assembly.ROOT, '위치': [0, 0, 0]}]
    if '기초' in by_role:
        part, pos = by_role['기초']
        out.append({'이름': '기초', '부품': part.name, '부착': '기둥.하단',
                    '위치': [round(p - b, 4) for p, b in zip(pos, root)]})
    return {'부품': out}, root


def pole_size(part):
    """기둥 부품 → (높이, 지름). 기둥은 파일 대신 infrastructure/parametric.py 로 만든다."""
    verts = [v for local, _ in part.blocks for v in local]
    height = round(max(v[1] for v in verts), 3)
    # SketchUp 내보내기 오차(0.051 등)를 없애 5mm 단위로
    diameter = round(round(2 * max(math.hypot(v[0], v[2]) for v in verts) / 0.005) * 0.005, 3)
    return height, diameter


def file_parts(parts):
    """파일로 쓰는 부품 (기초만. 기둥·표지판은 코드 생성)"""
    return [p for p in parts if p.role == '기초']


def write_parts(directory, parts):
    for part in file_parts(parts):
        path = assembly.part_path(directory, part.name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            f.writelines(part.csv_lines())


def verify(parts_directory, templates, specs, config, anchors):
    """실제 조립(infrastructure.assembly)한 결과를 원래 위치(anchors)로 옮겨 원래 템플릿과 비교
    → (기초 최대 오차, {템플릿: 표지판 판 차이})"""
    worst = 0.0
    sign_diffs = {}
    for name, t in templates.items():
        roles = classify(t.blocks, wall=signrules.mount_of(name) == '벽')
        pole_blocks = [b for i, b in enumerate(t.blocks) if roles.get(i) == '기둥']
        base_blocks = [b for i, b in enumerate(t.blocks) if roles.get(i) == '기초' and b.vertices]
        assembled = []
        images = {}   # 이미지 텍스처 → 생성한 판의 그 이미지 블록 (V 자처럼 여러 장이면 합쳐 비교)
        for placed in assembly.place(parts_directory, name, specs[name], config):
            blocks = _blocks_of(assembly.transform_lines(placed.lines, anchors[name]))
            if placed.name == '기둥':
                _check_pole(name, pole_blocks, blocks)
            elif placed.part == '생성:판':
                for b in blocks:
                    if b.texture in IMAGE_LABELS:
                        images.setdefault(b.texture, []).append(b)
            else:
                assembled += [(b.texture, b.vertices) for b in blocks]
        original = [(b.texture, b.vertices) for b in base_blocks]
        if len(original) != len(assembled):
            raise AssertionError(f'{name}: 기초 블록 수 {len(original)} != {len(assembled)}')
        remaining = list(assembled)
        for tex, verts in original:
            best = None
            for j, (t2, v2) in enumerate(remaining):
                if t2 != tex or len(v2) != len(verts):
                    continue
                d = max(max(abs(a[k] - b[k]) for k in range(3)) for a, b in zip(verts, v2))
                if best is None or d < best[0]:
                    best = (d, j)
            if best is None or best[0] > GEOMETRY_TOLERANCE + 1e-4:
                raise AssertionError(f'{name}: 맞는 블록 없음 ({tex}, {len(verts)}점, 차이 {best})')
            worst = max(worst, best[0])
            remaining.pop(best[1])
        sign_diffs[name] = {}
        for texture, label in IMAGE_LABELS.items():
            original_image = t.image_blocks(texture)
            if not original_image:
                if texture in images:
                    raise AssertionError(f'{name}: 원래 없던 {label} 이 규칙 배치에 있습니다')
                continue
            if texture not in images:
                raise AssertionError(f'{name}: 원래 있던 {label} 이 규칙 배치에 없습니다')
            diff = _box_diff(original_image, images[texture])
            if diff > SIGN_TOLERANCE:
                raise AssertionError(f'{name}: {label} 판이 원래 이미지 면과 {diff * 1000:.0f}mm 어긋남')
            sign_diffs[name][label] = diff
    return worst, sign_diffs


IMAGE_LABELS = {assembly.SIGN_TEXTURE: '표지면', 'R.png': '반경판', GRADE_IMAGE: '기울기판'}   # 원래 메시와 비교할 판 이미지


def _box(blocks):
    verts = [v for b in blocks for v in b.vertices]
    return [(min(v[k] for v in verts), max(v[k] for v in verts)) for k in range(3)]


def _box_diff(original, generated):
    a, b = _box(original), _box(generated)
    return max(abs(a[k][j] - b[k][j]) for k in range(3) for j in range(2))


POLE_TOLERANCE = 0.005  # 파라메트릭 기둥은 면수가 달라 외곽이 조금 다를 수 있다


def _check_pole(name, original, generated):
    a, b = _box(original), _box(generated)
    diff = max(abs(a[k][j] - b[k][j]) for k in range(3) for j in range(2))
    if diff > POLE_TOLERANCE:
        raise AssertionError(f'{name}: 생성한 기둥 외곽이 원래와 {diff * 1000:.1f}mm 다름 {a} / {b}')


def _blocks_of(lines):
    blocks, cur = [], None
    for line in lines:
        line = line.rstrip('\n')
        if line.split(',')[0].strip().lower() == 'createmeshbuilder':
            cur = []
            blocks.append(cur)
        if cur is not None and line.strip() and not line.strip().startswith(';'):
            cur.append(line)
    return [Block(b) for b in blocks]


def dump_assembly(config, specs):
    """사람이 고치기 쉽게: 설정 값·판·부품 하나를 한 줄로"""
    dumps = lambda v: json.dumps(v, ensure_ascii=False)
    out = ['{',
           f'  "_설명": {dumps(DESCRIPTION)},',
           '  "표지판": {']
    for key, value in config.items():
        if key != '판':
            out.append(f'    {dumps(key)}: {dumps(value)},')
    out.append('    "판": {')
    plates = list(config['판'].items())
    for n, (key, value) in enumerate(plates):
        out.append(f'      {dumps(key)}: {dumps(value)}' + (',' if n < len(plates) - 1 else ''))
    out += ['    }', '  },', '  "템플릿": {']
    items = list(specs.items())
    for n, (name, value) in enumerate(items):
        comma = ',' if n < len(items) - 1 else ''
        head = f'    {dumps(name)}: {{'
        if '벽기울기' in value:
            head += f'"벽기울기": {dumps(value["벽기울기"])},'
        if '표지면위치' in value:
            head += f' "표지면위치": {dumps(value["표지면위치"])},'
        out.append(head)
        for n2, key in enumerate(('부품', '표지판')):
            last = n2 == 1
            entries = value.get(key, [])
            if not entries:
                out.append(f'      {dumps(key)}: []' + ('' if last else ','))
                continue
            out.append(f'      {dumps(key)}: [')
            for m, entry in enumerate(entries):
                out.append(f'        {dumps(entry)}' + (',' if m < len(entries) - 1 else ''))
            out.append('      ]' + ('' if last else ','))
        out.append(f'    }}{comma}')
    out += ['  }', '}']
    return '\n'.join(out) + '\n'


DESCRIPTION = ('표지판: 사각 판 설정(크기·이미지)과 자동 배치 규칙 값. '
               '템플릿: 이름 → 부품(이름, parts/ 아래 경로 또는 "생성": 파라메트릭 부품, 부착점, '
               '부착점에서의 위치 [x, y, z]), 표지판(판마다 판 설정 이름, 판 중심 위치 [x, y, z](원점 기준), '
               '회전 [x, y, z](도), 두께 — 처음엔 자동 배치 규칙이 만들고 이후 자유롭게 고친다). 터널은 벽기울기(도). 원점 = 기둥 아래 가운데(터널은 벽에 붙은 표지면 중심, 표지면위치가 있으면 벽 위 점), '
               '선로 왼쪽 기준. 선로까지 거리는 구조물별 offset 설정. '
               'infrastructure/assembly.py, infrastructure/signrules.py 참고')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('directory')
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    templates, parts = split(args.directory)
    config, sizes = sign_config(templates)
    built = {name: build_spec(t, config) for name, t in templates.items()}
    specs = {name: spec for name, (spec, _) in built.items()}
    anchors = {name: anchor for name, (_, anchor) in built.items()}
    with tempfile.TemporaryDirectory() as tmp:
        write_parts(tmp, parts)
        worst, sign_diffs = verify(tmp, templates, specs, config, anchors)
    print(f'템플릿 {len(templates)}개 → 기초 부품 파일 {len(file_parts(parts))}개 + 파라메트릭 기둥 + 규칙 배치 표지판 '
          f'(기초 오차 최대 {worst * 1000:.2f}mm)')
    for part in parts:
        if part.role == '기둥':
            print(f'  (생성) 기둥 높이·지름 {pole_size(part)} ← {", ".join(part.used_by)}')
        else:
            print(f'  {part.name}: {len(part.blocks)}블록 {part.textures()} ← {", ".join(part.used_by)}')
    print('  원래 메시에서 뽑은 판 크기 (폭, 높이):')
    for key, variants in sizes.items():
        for size, users in sorted(variants.items(), key=lambda kv: -len(kv[1])):
            plate = config['판'].get(key) or config['판'][key.removesuffix('_벽')]
            used = '← 사용' if (plate['폭'], plate['높이']) == size else ''
            print(f'    {key} {size} ×{len(users)} {used}')
    print('  원래 메시에서의 원점 위치 (템플릿에는 안 넣음 — 구조물별 offset 설정 참고):')
    for name, spec in specs.items():
        tilt = f' 벽기울기 {spec["벽기울기"]}°' if '벽기울기' in spec else ''
        print(f'    {name}: {anchors[name]}{tilt}')
    print('  규칙 배치 판과 원래 이미지 면의 외곽 차이 (mm):')
    for name, diffs in sign_diffs.items():
        print(f'    {name}: ' + ', '.join(f'{k} {v * 1000:.0f}' for k, v in diffs.items()))
    if not args.apply:
        return
    for sub in ('기둥', '표지판'):  # 이전 방식의 부품 파일 정리
        old = os.path.join(args.directory, assembly.PARTS_DIR, sub)
        if os.path.isdir(old):
            for f in glob.glob(os.path.join(old, '*.csv')):
                os.remove(f)
            os.rmdir(old)
    write_parts(args.directory, parts)
    with open(os.path.join(args.directory, assembly.ASSEMBLY_FILE), 'w', encoding='utf-8') as f:
        f.write(dump_assembly(config, specs))
    for name in templates:
        os.remove(os.path.join(args.directory, f'{name}.csv'))
    print('적용 완료')


if __name__ == '__main__':
    main()
