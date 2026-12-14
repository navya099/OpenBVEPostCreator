"""통짜 템플릿 CSV를 부품(기초·기둥·표지판) + assembly.json 으로 나눈다.

사용::

    python tools/split_parts.py assets/curve/준고속철도            # 미리보기
    python tools/split_parts.py assets/curve/준고속철도 --apply    # 부품·조립 정보 쓰고 통짜 CSV 삭제

분류 규칙 (SketchUp 에서 내보낸 메시 블록 단위):
- 기초: 콘크리트 텍스처 블록, 그리고 기둥 아래끝 근처(0.4m 이내)에만 있는 블록(베이스 플레이트)
- 기둥: 기둥 텍스처(Metal_Corrogated) 블록과, 그 외곽 안에 들어가는 텍스처 없는 블록(마감·캡).
  파일로 쓰지 않고 높이·지름만 뽑아 파라메트릭 기둥(infrastructure/parametric.py)으로 바꾼다.
- 표지판: 나머지 전부. 다시 나눈다:
  - 표지면: 표지 텍스처(SP.png 등) 블록 + 높이 범위가 그 안에 드는 블록(알루미늄 판, 색 뒷면)
  - 반경판: R.png 블록 + 높이 범위가 그 안에 드는 블록
  - 뒷판: curve.png 블록
  - 부속: 어디에도 안 드는 블록 (브래킷 등)

같은 모양(기준점 기준 좌표 차이 1.5mm 이하, 면·텍스처 좌표·색·텍스처 같음)의 부품은 하나로 합친다.
표지면 텍스처(SP.png 등)는 ``표지.png`` 로 바꿔 저장해 주요점 종류와 관계없이 같은 부품을 쓴다.
조립 결과는 원래 템플릿과 블록 단위로 비교해 검증한다 (어긋나면 쓰지 않는다).
"""
import argparse
import glob
import json
import math
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure import assembly  # noqa: E402

POLE_TEXTURES = ('Metal_Corrogated_Shiny.jpg',)
FOUNDATION_TEXTURES = ('1486698214149_thumb550x550.jpg',)
SIGN_TYPES = ('SP', 'PC', 'CP', 'PS', 'BC', 'EC', 'BVC', 'VIP', 'EVC')
# 잘못 들어간 자리표시 텍스처 → 바른 이름 (준고속 EC_교량용의 반경판이 6000.png 로 되어 있었다)
TEXTURE_FIXES = {'6000.png': 'R.png'}
GEOMETRY_TOLERANCE = 0.0015
NORMAL_TOLERANCE = 0.01
ROLES = ('기초', '기둥', '표지판')


class Block:
    def __init__(self, lines):
        self.lines = lines
        self.vertices = []
        self.texture = None
        self.color = None
        for line in lines:
            p = [x.strip() for x in line.split(',')]
            key = p[0].lower()
            if key == 'addvertex':
                self.vertices.append([float(x) for x in p[1:7] if x != ''])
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


def classify(blocks):
    """블록 → 역할(기초/기둥/표지판)"""
    roles = {}
    poles = [b for b in blocks if b.texture in POLE_TEXTURES and b.vertices]
    pole_box = None
    if poles:
        boxes = [b.bbox() for b in poles]
        pole_box = [(min(bx[k][0] for bx in boxes), max(bx[k][1] for bx in boxes)) for k in range(3)]
    for i, b in enumerate(blocks):
        if not b.vertices:
            continue
        box = b.bbox()
        if b.texture in FOUNDATION_TEXTURES:
            roles[i] = '기초'
        elif b.texture in POLE_TEXTURES:
            roles[i] = '기둥'
        elif pole_box and b.texture is None and all(
                pole_box[k][0] - 0.01 <= box[k][0] and box[k][1] <= pole_box[k][1] + 0.01 for k in range(3)):
            roles[i] = '기둥'
        elif pole_box and box[1][1] <= pole_box[1][0] + 0.4:
            roles[i] = '기초'
        else:
            roles[i] = '표지판'
    return roles


SIGN_SUBPARTS = ('표지면', '반경판', '뒷판', '부속')


def split_sign(blocks, sign_texture):
    """표지판 블록 → [(역할, 블록들)] (표지면/반경판/뒷판/부속)"""
    seeds = {'표지면': [b for b in blocks if b.texture == sign_texture],
             '반경판': [b for b in blocks if TEXTURE_FIXES.get(b.texture, b.texture) == 'R.png'],
             '뒷판': [b for b in blocks if b.texture == 'curve.png']}
    seeded = {id(b) for bs in seeds.values() for b in bs}
    groups = {k: list(v) for k, v in seeds.items()}
    groups['부속'] = []
    for b in blocks:
        if id(b) in seeded:
            continue
        y0, y1 = b.bbox()[1]
        for key in ('표지면', '반경판'):
            if any(s.bbox()[1][0] - 0.02 <= y0 and y1 <= s.bbox()[1][1] + 0.02 for s in seeds[key]):
                groups[key].append(b)
                break
        else:
            groups['부속'].append(b)
    order = {id(b): i for i, b in enumerate(blocks)}
    return [(f'표지판', sorted(groups[k], key=lambda b: order[id(b)]), k) for k in SIGN_SUBPARTS if groups[k]]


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
        self.kind = kind  # 표지판 세부 (표지면/반경판/뒷판/부속)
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
    if part.role == '기둥':
        height = max(v[1] for local, _ in part.blocks for v in local)
        return f'기둥_{height:.2f}m'
    structures = sorted({u.split('_')[1].replace('용', '') for u in part.used_by})
    return f'{part.kind}_{"·".join(structures)}'


def split(directory):
    templates = {}
    parts = []
    for path in sorted(glob.glob(os.path.join(directory, '*.csv'))):
        name = os.path.basename(path)[:-4]
        if name.split('_')[0] not in SIGN_TYPES:
            continue
        blocks = parse_blocks(path)
        roles = classify(blocks)
        sign_texture = f'{name.split("_")[0]}.png'
        entries = []
        groups = []
        for role in ROLES:
            mine = [b for i, b in enumerate(blocks) if roles.get(i) == role]
            if role == '표지판':
                groups += split_sign(mine, sign_texture)
            elif mine:
                groups.append((role, mine))
        for role, mine, *sub in groups:
            part = Part(role, mine, sign_texture, sub[0] if sub else None)
            match = next((p for p in parts if p.same_shape(part)), None)
            if match is None:
                parts.append(part)
                match = part
            match.used_by.append(name)
            entries.append((match, anchor(mine)))
        templates[name] = (entries, blocks, sign_texture)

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


def build_spec(entries):
    """[(부품, 기준점 절대좌표)] → 부착점 구조 조립 정보

    기둥이 있으면 기둥 하단이 설치점, 기초는 기둥.하단, 표지면은 기둥.상단에 붙인다.
    기둥이 없으면(터널 벽부착) 표지면이 설치점. 반경판·뒷판·부속은 표지면.하단에 붙인다.
    """
    def rel(pos, base):
        return [round(p - b, 4) for p, b in zip(pos, base)]

    named = [(part.kind or part.role, part, pos) for part, pos in entries]
    by_name = {n: (part, pos) for n, part, pos in named}
    if '기둥' in by_name:
        root_name = '기둥'
    else:
        root_name = '표지면' if '표지면' in by_name else named[0][0]
    root_part, root = by_name[root_name]
    points = {}

    def add_points(name, part, pos):
        top = max(v[1] for local, _ in part.blocks for v in local)
        points[f'{name}.하단'] = pos
        points[f'{name}.상단'] = [pos[0], round(pos[1] + top, 4), pos[2]]

    if root_name == '기둥':
        height, diameter = pole_size(root_part)
        out = [{'이름': '기둥', '생성': '기둥', '높이': height, '지름': diameter,
                '부착': assembly.ROOT, '위치': [0, 0, 0]}]
    else:
        out = [{'이름': root_name, '부품': root_part.name, '부착': assembly.ROOT, '위치': [0, 0, 0]}]
    add_points(root_name, root_part, root)
    order = ['기초', '표지면', '반경판', '뒷판', '부속']
    for name in sorted((n for n, _, _ in named if n != root_name), key=order.index):
        part, pos = by_name[name]
        if name == '기초':
            ref = f'{root_name}.하단'
        elif name == '표지면':
            ref = f'{root_name}.상단'
        else:
            ref = '표지면.하단' if '표지면' in by_name else f'{root_name}.하단'
        out.append({'이름': name, '부품': part.name, '부착': ref, '위치': rel(pos, points[ref])})
        add_points(name, part, pos)
    return {assembly.ROOT: root, '부품': out}


def pole_size(part):
    """기둥 부품 → (높이, 지름). 기둥은 파일 대신 infrastructure/parametric.py 로 만든다."""
    verts = [v for local, _ in part.blocks for v in local]
    height = round(max(v[1] for v in verts), 3)
    # SketchUp 내보내기 오차(0.051 등)를 없애 5mm 단위로
    diameter = round(round(2 * max(math.hypot(v[0], v[2]) for v in verts) / 0.005) * 0.005, 3)
    return height, diameter


def file_parts(parts):
    """파일로 쓰는 부품 (기둥은 파라메트릭이라 제외)"""
    return [p for p in parts if p.role != '기둥']


def write_parts(directory, parts):
    for part in file_parts(parts):
        path = assembly.part_path(directory, part.name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            f.writelines(part.csv_lines())


def verify(parts_directory, templates, specs):
    """실제 조립(infrastructure.assembly)한 결과와 원래 템플릿을 블록 단위로 비교"""
    worst = 0.0
    for name, (entries, blocks, sign_texture) in templates.items():
        roles = classify(blocks)
        pole_blocks = [b for i, b in enumerate(blocks) if roles.get(i) == '기둥']
        blocks = [b for i, b in enumerate(blocks) if roles.get(i) != '기둥']
        assembled = []
        for placed in assembly.place(parts_directory, name, specs[name]):
            if placed.name == '기둥':
                _check_pole(name, pole_blocks, _blocks_of(placed.lines))
                continue
            for b in _blocks_of(placed.lines):
                tex = sign_texture if b.texture == assembly.SIGN_TEXTURE else b.texture
                assembled.append((tex, b.vertices))
        original = [(TEXTURE_FIXES.get(b.texture, b.texture), b.vertices) for b in blocks if b.vertices]
        if len(original) != len(assembled):
            raise AssertionError(f'{name}: 블록 수 {len(original)} != {len(assembled)}')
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
    return worst


POLE_TOLERANCE = 0.005  # 파라메트릭 기둥은 면수가 달라 외곽이 조금 다를 수 있다


def _check_pole(name, original, generated):
    def box(blocks):
        verts = [v for b in blocks for v in b.vertices]
        return [(min(v[k] for v in verts), max(v[k] for v in verts)) for k in range(3)]
    a, b = box(original), box(generated)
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


def dump_assembly(data):
    """사람이 고치기 쉽게 부품 하나를 한 줄로"""
    dumps = lambda v: json.dumps(v, ensure_ascii=False)
    out = ['{']
    items = list(data.items())
    for n, (name, value) in enumerate(items):
        comma = ',' if n < len(items) - 1 else ''
        if isinstance(value, str):
            out.append(f'  {dumps(name)}: {dumps(value)}{comma}')
            continue
        out.append(f'  {dumps(name)}: {{')
        out.append(f'    {dumps(assembly.ROOT)}: {dumps(value[assembly.ROOT])},')
        out.append(f'    "부품": [')
        for m, entry in enumerate(value['부품']):
            c2 = ',' if m < len(value['부품']) - 1 else ''
            out.append(f'      {dumps(entry)}{c2}')
        out.append('    ]')
        out.append(f'  }}{comma}')
    out.append('}')
    return '\n'.join(out) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('directory')
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    templates, parts = split(args.directory)
    specs = {name: build_spec(entries) for name, (entries, _, _) in templates.items()}
    with tempfile.TemporaryDirectory() as tmp:
        write_parts(tmp, parts)
        worst = verify(tmp, templates, specs)
    print(f'템플릿 {len(templates)}개 → 부품 파일 {len(file_parts(parts))}개 + 파라메트릭 기둥 '
          f'(조립 오차 최대 {worst * 1000:.2f}mm)')
    for part in parts:
        if part.role == '기둥':
            print(f'  (생성) 기둥 높이·지름 {pole_size(part)} ← {", ".join(part.used_by)}')
        else:
            print(f'  {part.name}: {len(part.blocks)}블록 {part.textures()} ← {", ".join(part.used_by)}')
    if not args.apply:
        return
    write_parts(args.directory, parts)
    data = {'_설명': '템플릿 이름 → 설치점과 부품(이름, parts/ 아래 경로 또는 "생성": 파라메트릭 부품, 부착점, '
                   '부착점에서의 위치 [x, y, z]). infrastructure/assembly.py 참고'}
    data.update(specs)
    with open(os.path.join(args.directory, assembly.ASSEMBLY_FILE), 'w', encoding='utf-8') as f:
        f.write(dump_assembly(data))
    for name in templates:
        os.remove(os.path.join(args.directory, f'{name}.csv'))
    print('적용 완료')


if __name__ == '__main__':
    main()
