"""표지판 배치 — 자동 배치 규칙(처음 한 번)과 판 배치 데이터(사용자가 자유롭게 고침)

표지판은 파일 템플릿 없이 판 중심이 원점인 사각 판(``parametric.plate_lines``)으로 만든다.
템플릿의 ``"표지판"`` 목록이 판 배치 데이터다. 판 하나::

    {"이름": "반경판", "판": "반경판", "위치": [0.0, 1.75, 0.0], "회전": [0, 180, 0], "두께": 0.056}

- ``판``: assembly.json ``"표지판"."판"`` 의 판 설정 이름 (크기·이미지). 같은 판을 여러 장 써도 된다.
- ``위치``: 판 중심(기준점)의 원점(기둥 아래 가운데) 기준 좌표 [x, y, z] (m).
- ``회전``: [x, y, z] 축 회전 (도). x → y → z 순서로 돈다 (행렬 Rz·Ry·Rx).
  y 180 이면 판을 뒤집어 이미지가 +z(뒤) 를 본다. 벽 부착판은 y ∓90 으로 선로를 보게 한다.
- 선택: ``두께`` (없으면 설정의 두께), ``뒷면`` (판 설정의 뒷면 대신 쓸 재질), ``폭``·``높이`` (판 설정 대신).

부착기는 판 중심을 ``위치`` 에 놓고 ``회전`` 만큼 돌리면 끝이다. 판끼리, 판과 기둥 사이에 부착 관계는 없다.
그래서 기둥 하나에 판을 몇 장이든 어디든 둘 수 있고, UI 에서 판마다 위치·회전을 바꾸면 그대로 반영된다.

자동 배치 규칙 (``auto_layout``): 템플릿에 ``"표지판"`` 목록이 없을 때, 또는 처음 만들 때 위 데이터를 만든다.
좌표: x 는 선로 가로(템플릿은 선로 왼쪽 기준이라 선로 중심은 +x 쪽), y 위, z 열차 진행 방향. 판 앞면은 -z.

어떤 판을 붙이나 (제표 종류별, ``PLATE_RULES``)
    곡선표: 위에서부터 [반경판(SP·BC·PS·EC만), 표지면]
      - 표지면: 앞·뒤 모두 표지 이미지 (``표지.png`` → 주요점 이미지)
      - 반경판: 곡선에 들어가는 열차가 보는 면에 R 이미지 — SP·BC 는 앞(-z), PS·EC 는 뒤집어(회전 y 180) 뒤(+z).
    거리표: [표지면] 하나. 판 설정은 템플릿 종류 이름(``km표`` / ``m표``), 앞·뒤 모두 표지 이미지.
    기울기표: 위에서부터 [기울기판(VIP만, ``VIP_기울기표.png``), 표지면(BVC·VIP·EVC 이미지)].

어디에 붙이나 (구조물별, ``MOUNTS``)
    토공 (기둥중앙): 판들을 기둥 축에 가운데 맞춰 기둥 꼭대기부터 아래로 쌓는다. 판 두께는
                    ``두께`` 와 (기둥 지름 + 2×``기둥여유``) 중 큰 값 — 판이 기둥을 감싼다.
    교량 (기둥측면): 쌓는 방식은 같고, 판의 기둥 쪽 끝을 기둥 뒷면(선로 반대쪽)에 맞춰 선로 쪽으로 내민다.
                    판 설정에 ``"교량_가운데": true`` 면 교량에서도 기둥 축 가운데 (준고속 km표).
    기둥 앞면 (``"기둥방식": "앞면"``, 기울기표·일반철도 곡선표): 얇은 판(``두께``)을 기둥 앞(-z) 에 붙인다
                    (이미지가 뒤를 보는 판은 기둥 뒤 +z). 판 뒷면이 기둥 면에서 ``기둥_판_간격`` 떨어지고,
                    판의 기둥 쪽 끝은 기둥 뒷면에 맞춰 선로 쪽으로 내민다 (판 설정 ``가운데`` 면 기둥 가운데).
                    꼭대기(+ 판 설정 ``기둥위``, 교량은 ``교량_기둥위`` 가 있으면 그 값)부터 ``간격`` 을 두고 아래로 쌓는다.
    판 설정 ``"뒤집기": true`` 면 이미지 면을 규칙과 반대로 (도시철도 기울기판: 뒤 +z 만 이미지).
    표지판 설정 ``판`` 에 없는 판은 붙이지 않는다 (일반철도 곡선표: 표지면 없이 반경판만).
    터널 (벽):     원점 = 벽에 붙은 표지면의 판 중심. 표지면은 뒷면이 벽에 닿고 선로를 본다.
                    나머지 판(반경판·기울기판)은 표지면 위 ``벽_반경판_간격``(또는 ``벽_위판_간격``) 에
                    벽과 직각으로 선로 쪽에 내민다.
                    템플릿에 ``표지면위치`` 가 있으면 원점은 벽 위 점이고 표지면 중심은 그 위치다 (기울기표:
                    원래 메시 그대로 벽 위 외곽 가운데가 원점이라 VIP·BVC·EVC 높이 관계가 유지된다).
                    템플릿의 ``벽기울기``(도) 만큼 표지면 중심을 축으로 전체를 기울인다
                    (위가 선로에서 멀어지는 쪽이 +).
    터널 깃발 (``"벽방식": "깃발"``, 일반철도 기울기표): 벽에 붙는 표지면 없이 판들이 모두 벽과 직각으로
                    선로 쪽에 내민다. 원점 = 벽 위 점, 템플릿 ``표지면위치`` = 판 무리의 벽 쪽 끝 가운데,
                    ``벽기울기`` 만큼 그 점을 축으로 기운다. 판 두께 ``벽두께``.
    기둥 선로면 (``"기둥방식": "선로면"``, 도시철도 곡선표): 판(``두께``)이 기둥의 선로 쪽 면에 붙어 회전 y ∓90 으로
                    선로를 본다 (뒷면 ``옆면`` 재질). 위 끝 = 기둥 꼭대기 + 판 설정 ``기둥위``(음수면 아래).
    기둥 옆 (``"기둥방식": "옆"``, 도시철도 거리표): 얇은 판(``두께``)이 기둥 축 평면에 서고, 판 안쪽 끝이
                    기둥 면에서 ``기둥_판_간격`` 만큼 선로 쪽으로 떨어진다 (원래 메시의 브래킷은 만들지 않는다).
    기둥 V자 (``"기둥방식": "V"``, 일반철도 거리표): 같은 V 자 머리가 기둥을 감싼다. 받침 뒷면이 기둥 축에서
                    ``V_뒤`` 뒤, 받침 두께 ``V_받침``. 판 설정 ``기둥위`` 만큼 기둥 꼭대기보다 솟는다.
    터널 V자 (``"벽방식": "V"``, 거리표): 원점 = 벽 위 표지 가운데 높이. 벽에서 ``벽_간격`` 만큼 받침(판 설정
                    ``받침``)을 대고, 그 앞에 표지면 두 장을 V 자(삼각기둥)로 세운다. 각 판은 벽 법선과 ``V각``(도)
                    만큼 틀어져 한 장은 앞(-z), 한 장은 뒤(+z) 열차를 본다. 판 뒷면(V 안쪽)은 ``옆면`` 재질.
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
    rotation: tuple  # 회전 [x, y, z] (도)


def curve_plates(kind: str) -> list[tuple[str, str, str]]:
    """곡선표 판 목록 (위에서 아래): [(판 이름, 판 설정 이름, 이미지 면 '앞'/'뒤')]"""
    plates = []
    if kind in CURVE_ENTRY_SIDE:
        plates.append(('반경판', '반경판', CURVE_ENTRY_SIDE[kind]))
    plates.append(('표지면', '표지면', '앞'))
    return plates


def km_plates(kind: str) -> list[tuple[str, str, str]]:
    """거리표 판 목록: 표지면 하나, 판 설정은 종류 이름 (km표 / m표)"""
    return [('표지면', kind, '앞')]


def grade_plates(kind: str) -> list[tuple[str, str, str]]:
    """기울기표 판 목록 (위에서 아래): VIP 는 기울기판 + 표지면, BVC·EVC 는 표지면"""
    plates = [('기울기판', '기울기판', '앞')] if kind == 'VIP' else []
    return plates + [('표지면', '표지면', '앞')]


PLATE_RULES = {'곡선표': curve_plates, '거리표': km_plates, '기울기표': grade_plates}


def split_template_name(template_name: str) -> tuple[str, str]:
    """SP_토공용 → ('SP', '토공')"""
    kind, _, structure = template_name.partition('_')
    return kind, structure.removesuffix('용')


def mount_of(template_name: str) -> str:
    structure = split_template_name(template_name)[1]
    if structure not in MOUNTS:
        raise ValueError(f'{template_name}: 표지판 설치 규칙이 없는 구조물 ({structure})')
    return MOUNTS[structure]


TOWARD_TRACK = 1   # 템플릿은 선로 왼쪽 기준: 선로 중심 쪽 x 방향 (오른쪽은 .freeobj 회전 180)


def plate_key(config: dict, name: str, mount: str) -> str:
    """판 설정 이름: 벽 설치는 '<이름>_벽' 이 있으면 그것, 아니면 '<이름>' (이름 = 규칙의 판 설정 이름)"""
    key = f'{name}_벽' if mount == '벽' and f'{name}_벽' in config['판'] else name
    if key not in config['판']:
        raise ValueError(f'표지판 설정에 판 "{key}" 이 없습니다')
    return key


def plate_spec(config: dict, name: str, mount: str) -> dict:
    return config['판'][plate_key(config, name, mount)]


# ---- 자동 배치 규칙: 판 배치 데이터를 만든다 ----

def auto_layout(template_name: str, spec: dict, config: dict) -> list[dict]:
    """규칙으로 판 배치 데이터(템플릿 "표지판" 목록)를 만든다. 위치는 원점(기둥 아래 가운데) 기준."""
    kind, _ = split_template_name(template_name)
    rule = PLATE_RULES.get(config.get('종류', '곡선표'))
    if rule is None:
        raise ValueError(f'표지판 종류 규칙이 없습니다: {config.get("종류")}')
    # 표지판 설정에 없는 판은 붙이지 않는다 (일반철도 곡선표는 반경판만)
    plates = [p for p in rule(kind) if p[1] in config['판'] or f'{p[1]}_벽' in config['판']]
    mount = mount_of(template_name)
    # 판 설정 "뒤집기": 이미지가 규칙과 반대 면 (도시철도 기울기판은 뒤 +z)
    plates = [(name, key, {'앞': '뒤', '뒤': '앞'}[side])
              if config['판'].get(plate_key(config, key, mount), {}).get('뒤집기') else (name, key, side)
              for name, key, side in plates]
    toward = TOWARD_TRACK
    if mount == '벽' and config.get('벽방식') == 'V':
        return _wall_v(plates, toward, config, mount)
    if mount == '벽' and config.get('벽방식') == '깃발':
        return _wall_flags(plates, toward, spec.get('벽기울기', 0.0), config, mount, spec.get('표지면위치', (0, 0, 0)))
    if mount == '벽':
        return _wall(plates, toward, spec.get('벽기울기', 0.0), config, mount, spec.get('표지면위치', (0, 0, 0)))
    pole = next((e for e in spec['부품'] if e.get('생성') == '기둥'), None)
    if pole is None:
        raise ValueError(f'{template_name}: 기둥 설치 표지인데 기둥이 없습니다')
    if config.get('기둥방식') == 'V':
        return _pole_v(plates, toward, pole, config, mount)
    return _on_pole(plates, toward, pole, config, mount)


def _item(name, key, position, rotation, thickness, back=None):
    item = {'이름': name, '판': key, '위치': [_r(v) for v in position], '회전': [_r(v, 3) for v in rotation],
            '두께': _r(thickness)}
    if back:
        item['뒷면'] = back
    return item


def _r(v, digits=4):
    v = float(round(v, digits))
    return 0.0 if v == 0 else v


def _on_pole(plates, toward, pole, config, mount):
    """기둥(원점 = 기둥 아래 가운데) 꼭대기부터 아래로 쌓는다"""
    diameter = pole['지름']
    base = pole.get('위치', [0, 0, 0])
    thickness = max(config['두께'], diameter + 2 * config.get('기둥여유', 0.0))
    front = config.get('기둥방식') == '앞면'
    side = config.get('기둥방식') == '옆'
    facing = config.get('기둥방식') == '선로면'
    if front or side or facing:   # 기둥 앞(-z)에 붙거나 기둥 옆에 떨어져 서는 얇은 판
        thickness = config['두께']
    z_off = diameter / 2 + config.get('기둥_판_간격', 0.0) + thickness / 2 if front else 0.0
    out = []
    y = base[1] + pole['높이']
    for n, (name, key, image_side) in enumerate(plates):
        key = plate_key(config, key, mount)
        w, h = config['판'][key]['폭'], config['판'][key]['높이']
        if n == 0:   # 맨 위 판이 기둥 꼭대기보다 솟는 높이 (교량은 교량_기둥위가 있으면 그 값)
            spec = config['판'][key]
            y += spec.get('교량_기둥위', spec.get('기둥위', 0.0)) if mount == '기둥측면' else spec.get('기둥위', 0.0)
        if front:   # 이미지가 뒤를 보는 판은 기둥 뒤(+z)에 붙는다
            centred = config['판'][key].get('가운데', False)
            z = base[2] + (z_off if image_side == '뒤' else -z_off)
        else:
            centred = mount == '기둥중앙' or config['판'][key].get('교량_가운데')
            z = base[2]
        if facing:   # 기둥의 선로 쪽 면에 붙어 선로를 본다, 뒷면은 옆면 재질
            out.append(_item(name, key, (base[0] + toward * (diameter / 2 + thickness / 2), y - h / 2, base[2]),
                             (0, -90 * toward, 0), thickness, back=config['옆면']))
            y -= h + config.get('간격', 0.0)
            continue
        if side:   # 판 안쪽 끝이 기둥 면에서 기둥_판_간격 떨어진다 (선로 쪽)
            x = base[0] + toward * (diameter / 2 + config.get('기둥_판_간격', 0.0) + w / 2)
        else:
            x = base[0] + (0.0 if centred else toward * (w / 2 - diameter / 2))
        out.append(_item(name, key, (x, y - h / 2, z), (0, 180 if image_side == '뒤' else 0, 0), thickness))
        y -= h + config.get('간격', 0.0)
    return out


def _wall(plates, toward, tilt_degrees, config, mount, base=(0, 0, 0)):
    """표지면 중심 = base (템플릿 "표지면위치", 없으면 원점). 나머지 판은 그 위에 벽과 직각으로."""
    tilt = toward * tilt_degrees
    thickness = config['벽두께']
    (flat_name, flat_key, _), flags = plates[-1], plates[:-1]
    key = plate_key(config, flat_key, mount)
    sign = config['판'][key]
    base = tuple(base)
    out = [_item(flat_name, key, base, (0, -90 * toward, tilt), thickness, back=config['옆면'])]
    tilt_m = rotation_z(math.radians(tilt))
    wall_x = -toward * thickness / 2
    y = sign['높이'] / 2 + config.get('벽_위판_간격', config.get('벽_반경판_간격', 0.0))
    for name, key, image_side in reversed(flags):
        key = plate_key(config, key, mount)
        w, h = config['판'][key]['폭'], config['판'][key]['높이']
        local = (wall_x + toward * w / 2, y + h / 2, 0.0)
        out.append(_item(name, key, _add(base, _apply(tilt_m, local)), (0, 180 if image_side == '뒤' else 0, tilt),
                         thickness))
        y += h + config.get('간격', 0.0)
    return out


def _wall_flags(plates, toward, tilt_degrees, config, mount, base=(0, 0, 0)):
    """벽에 붙는 표지면 없이 판들이 모두 벽과 직각으로 선로 쪽에 내민다 (일반철도 기울기표 터널).
    base (템플릿 "표지면위치", 없으면 원점) = 판 무리의 벽 쪽 끝 가운데. 위에서부터 ``간격`` 을 두고 쌓는다."""
    tilt = toward * tilt_degrees
    tilt_m = rotation_z(math.radians(tilt))
    keys = [plate_key(config, key, mount) for _, key, _ in plates]
    heights = [config['판'][k]['높이'] for k in keys]
    y = (sum(heights) + config.get('간격', 0.0) * (len(keys) - 1)) / 2
    out = []
    for (name, _, image_side), key, h in zip(plates, keys, heights):
        local = (toward * config['판'][key]['폭'] / 2, y - h / 2, 0.0)
        out.append(_item(name, key, _add(tuple(base), _apply(tilt_m, local)),
                         (0, 180 if image_side == '뒤' else 0, tilt), config['벽두께']))
        y -= h + config.get('간격', 0.0)
    return out


def _wall_v(plates, toward, config, mount):
    """원점 = 벽 위 표지 가운데 높이. 받침 + 표지면 두 장을 V 자로 (앞 열차용, 뒤 열차용)."""
    (name, key, _), = plates
    return _v_shape(name, plate_key(config, key, mount), toward, config, 0.0, config['벽_간격'], (0.0, 0.0))


def _pole_v(plates, toward, pole, config, mount):
    """기둥을 감싸는 V 자 머리: 받침 뒷면이 기둥 축에서 ``V_뒤`` 만큼 뒤(선로 반대쪽), 받침 두께 ``V_받침``.
    맨 위가 기둥 꼭대기 + 판 설정 ``기둥위``."""
    (name, key, _), = plates
    key = plate_key(config, key, mount)
    base = pole.get('위치', [0, 0, 0])
    spec = config['판'][key]
    y = base[1] + pole['높이'] + spec.get('기둥위', 0.0) - spec['높이'] / 2
    return _v_shape(name, key, toward, config, base[0] - toward * config['V_뒤'], config['V_받침'], (y, base[2]))


def _v_shape(name, key, toward, config, back_x, gap, centre_yz):
    """받침(x = back_x … back_x + gap, 선로 쪽으로) + 그 앞에 표지면 두 장을 V 자로. 꼭짓점이 선로를 본다."""
    w, h = config['판'][key]['폭'], config['판'][key]['높이']
    t, angle = config['벽두께'], math.radians(config['V각'])
    y, z0 = centre_yz
    half = w * math.sin(angle)                    # V 의 받침 쪽 너비 / 2
    out = [_item('받침', '받침', (back_x + toward * gap / 2, y, z0), (0, 90, 0), gap)]
    out[0]['폭'], out[0]['높이'] = _r(2 * half), _r(h)
    for suffix, z_sign, ry in (('앞', -1, -toward * config['V각']), ('뒤', 1, 180 + toward * config['V각'])):
        normal = (toward * math.sin(angle), 0.0, z_sign * math.cos(angle))
        face = (back_x + toward * (gap + w / 2 * math.cos(angle)), y, z0 + z_sign * half / 2)
        centre = tuple(f - n * t / 2 for f, n in zip(face, normal))
        out.append(_item(f'{name}_{suffix}', key, centre, (0, ry, 0), t, back=config['옆면']))
    return out


# ---- 판 배치 데이터 → 놓을 판 ----

def resolve(item: dict, root, config: dict) -> Plate:
    """판 배치 데이터 하나 → 생성 입력·기준점(템플릿 좌표)·회전 행렬"""
    key = item['판']
    if key not in config['판']:
        raise ValueError(f'{item.get("이름", key)}: 표지판 설정에 판 "{key}" 이 없습니다')
    spec = config['판'][key]
    entry = {'생성': '판', '폭': item.get('폭', spec['폭']), '높이': item.get('높이', spec['높이']),
             '두께': item.get('두께', config['두께']), '앞면': spec['텍스처'],
             '뒷면': item.get('뒷면', spec.get('뒷면')), '옆면': config['옆면']}
    rotation = tuple(item.get('회전', (0, 0, 0)))
    origin = tuple(r + p for r, p in zip(root, item.get('위치', (0, 0, 0))))
    return Plate(item['이름'], entry, origin, rotation_matrix(rotation), rotation)


def rotation_matrix(degrees) -> tuple:
    """[x, y, z] 도 → Rz·Ry·Rx (x 축부터 돈다)"""
    rx, ry, rz = (math.radians(d) for d in degrees)
    return _mul(rotation_z(rz), _mul(rotation_y(ry), rotation_x(rx)))


def rotation_x(angle: float):
    c, s = math.cos(angle), math.sin(angle)
    return ((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c))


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
