"""통짜 템플릿 CSV 를 부착 템플릿 좌표로 옮긴다: 원점 = 기둥 아래 가운데, 선로 왼쪽 기준.

선로에서 얼마나 떨어져 세우는지는 템플릿에 넣지 않는다 — 구조물별 offset 설정이 .freeobj x·y 로 정한다.

사용::

    python tools/recenter_templates.py assets            # 미리보기 (원래 위치 출력)
    python tools/recenter_templates.py assets --apply    # CSV 고쳐 쓰기

규칙:
- 파일 끝의 ``RotateAll``/``TranslateAll`` 은 정점에 반영하고 지운다 (실제 보이는 위치 기준).
- 기둥: 기둥 텍스처(Metal_Corrogated) 블록 중 0.5m 이상 서 있는 것의 (x 가운데, y 맨 아래, z 가운데) 가 원점.
- 기둥이 없으면(터널 벽 부착 등): 원점 = (벽 쪽 x 끝, 외곽 y 가운데, 외곽 z 가운데). 벽 쪽 = 선로 반대쪽.
- 선로 오른쪽(+x) 기준으로 만든 템플릿(도시철도)은 원점 둘레로 y 축 180° 돌려 왼쪽 기준으로 바꾼다.
  오른쪽에 놓을 때 .freeobj 회전 180 이 다시 돌려 원래 모습이 된다.
- 이미 원점 기준이면 그대로 둔다 (여러 번 돌려도 같다).
"""
import argparse
import glob
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.assembly import fmt  # noqa: E402

POLE_TEXTURES = ('Metal_Corrogated_Shiny.jpg',)
MIN_POLE_HEIGHT = 0.5
RIGHT_SIDE_X = 0.5      # 원래 위치 x 가 이보다 크면 선로 오른쪽 기준으로 만든 템플릿
TOLERANCE = 1e-4
HEADER = ';부착 템플릿 좌표: 원점 = '
# 곡선표 뒤에 붙는 CSV(도시철도 속도제한표)는 곡선표 원점을 쓴다 — 따로 옮기지 않는다
FOLLOWS = '곡선표 원점'


def _cmd(line):
    return line.split(',')[0].strip().lower()


def _numbers(line):
    return [float(x) for x in line.split(',')[1:] if x.strip()]


def _rotate(v, axis, degrees):
    """Rodrigues 회전"""
    n = math.sqrt(sum(a * a for a in axis))
    if n == 0 or degrees % 360 == 0:
        return list(v)
    k = [a / n for a in axis]
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    dot = sum(k[i] * v[i] for i in range(3))
    cross = [k[1] * v[2] - k[2] * v[1], k[2] * v[0] - k[0] * v[2], k[0] * v[1] - k[1] * v[0]]
    return [v[i] * c + cross[i] * s + k[i] * dot * (1 - c) for i in range(3)]


class Mesh:
    """CSV 줄 + 정점(실제 위치) — 전체 변환(…All)을 정점에 반영한 상태"""

    def __init__(self, lines):
        self.lines = []
        self.vertices = {}   # 줄 번호 → [x, y, z, (nx, ny, nz)]
        self.blocks = []     # [(텍스처, [줄 번호])]
        self.baked = []
        for line in lines:
            cmd = _cmd(line)
            if cmd in ('translateall', 'rotateall'):
                self._apply_all(cmd, _numbers(line))
                self.baked.append(line.strip())
                continue
            i = len(self.lines)
            self.lines.append(line)
            if cmd == 'createmeshbuilder':
                self.blocks.append([None, []])
            elif cmd == 'addvertex' and self.blocks:
                self.vertices[i] = _numbers(line)
                self.blocks[-1][1].append(i)
            elif cmd == 'loadtexture' and self.blocks:
                self.blocks[-1][0] = line.split(',')[1].strip()
            elif cmd in ('translate', 'rotate', 'scale', 'scaleall', 'mirror', 'mirrorall', 'shear', 'shearall',
                         'cube', 'cylinder'):
                raise ValueError(f'지원하지 않는 명령: {line.strip()}')

    def _apply_all(self, cmd, args):
        for v in self.vertices.values():
            if cmd == 'translateall':
                v[0:3] = [v[k] + args[k] for k in range(3)]
            else:
                v[0:3] = _rotate(v[0:3], args[0:3], args[3])
                if len(v) >= 6:
                    v[3:6] = _rotate(v[3:6], args[0:3], args[3])

    def box(self, indices=None):
        vs = [self.vertices[i] for i in (indices if indices is not None else self.vertices)]
        return [(min(v[k] for v in vs), max(v[k] for v in vs)) for k in range(3)]

    def pole_box(self):
        """0.5m 이상 서 있는 기둥 블록 중 가장 아래로 내려간 것의 외곽"""
        boxes = [self.box(idx) for tex, idx in self.blocks if tex in POLE_TEXTURES and idx]
        boxes = [b for b in boxes if b[1][1] - b[1][0] >= MIN_POLE_HEIGHT]
        return min(boxes, key=lambda b: b[1][0]) if boxes else None

    def anchor(self):
        """→ (원점의 원래 위치, 오른쪽 기준 여부, 기둥 여부)"""
        pole = self.pole_box()
        if pole:
            x = (pole[0][0] + pole[0][1]) / 2
            right = x > RIGHT_SIDE_X
            return [x, pole[1][0], (pole[2][0] + pole[2][1]) / 2], right, True
        box = self.box()
        right = (box[0][0] + box[0][1]) / 2 > RIGHT_SIDE_X
        wall_x = box[0][1] if right else box[0][0]
        return [wall_x, (box[1][0] + box[1][1]) / 2, (box[2][0] + box[2][1]) / 2], right, False

    def recenter(self, origin, right):
        for i, v in self.vertices.items():
            p = [v[k] - origin[k] for k in range(3)]
            n = list(v[3:6])
            if right:   # y 축 180°
                p = [-p[0], p[1], -p[2]]
                if n:
                    n = [-n[0], n[1], -n[2]]
            v[0:3] = p
            if n:
                v[3:6] = n
            self.lines[i] = 'AddVertex, ' + ', '.join(fmt(x) for x in v) + ',\n'


def recenter_file(path, apply=False):
    """→ (원점의 원래 위치, 오른쪽 기준, 기둥 여부, 반영한 …All 명령) 또는 정점이 없으면 None"""
    with open(path, encoding='utf-8') as f:
        lines = f.readlines()
    if lines and not lines[-1].endswith('\n'):
        lines[-1] += '\n'
    if lines and lines[0].startswith(HEADER + FOLLOWS):   # 다른 템플릿 뒤에 붙는 CSV: 그 템플릿 원점 그대로
        return ([0.0, 0.0, 0.0], False, False, [], False) if Mesh(lines).vertices else None
    lines = [ln for ln in lines if not ln.startswith(HEADER)]
    mesh = Mesh(lines)
    if not mesh.vertices:
        return None
    origin, right, pole = mesh.anchor()
    moved = right or mesh.baked or any(abs(c) > TOLERANCE for c in origin)
    if apply and moved:
        mesh.recenter(origin, right)
        what = '기둥 아래 가운데' if pole else '벽 쪽 끝 (기둥 없음)'
        header = (f'{HEADER}{what}, 선로 왼쪽 기준 (선로 중심 +x). 선로까지 거리는 구조물별 offset 설정. '
                  f'원래 위치 ({", ".join(fmt(c) for c in origin)})'
                  + (', 오른쪽 기준이라 y 축 180° 돌림' if right else '')
                  + (f', 반영: {" / ".join(mesh.baked)}' if mesh.baked else '') + '\n')
        with open(path, 'w', encoding='utf-8') as f:
            f.writelines([header] + mesh.lines)
    return origin, right, pole, mesh.baked, moved


def template_files(root):
    """에셋 폴더 아래 통짜 템플릿 CSV (parts/ 부품 파일 제외)"""
    return sorted(p for p in glob.glob(os.path.join(root, '**', '*.csv'), recursive=True)
                  if f'{os.sep}parts{os.sep}' not in p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('directory')
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    for path in template_files(args.directory):
        result = recenter_file(path, args.apply)
        name = os.path.relpath(path, args.directory)
        if result is None:
            print(f'  {name}: 정점 없음 (빈 템플릿) — 그대로')
            continue
        origin, right, pole, baked, moved = result
        note = ('기둥' if pole else '벽') + (' 오른쪽→왼쪽 180°' if right else '') + (f' {baked}' if baked else '')
        state = '옮김' if moved else '이미 원점'
        print(f'  {name}: 원래 원점 ({", ".join(fmt(c) for c in origin)}) {note} — {state}')
    if not args.apply:
        print('미리보기입니다. --apply 로 고쳐 씁니다.')


if __name__ == '__main__':
    main()
