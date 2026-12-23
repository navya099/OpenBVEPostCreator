"""표지판을 구조물 단면에 자동 맞춤 (Qt 없음)

터널 — 그 측점의 터널 단면에서 벽까지 거리를 재서 표지판 뒷면을 벽에 붙인다 (x)

- 대상: 구조물이 터널이고 x 를 직접 넣지 않은 표지판 (Sign.x 가 None). 직접 넣은 x 는 그대로 쓴다.
- 결과는 Sign.fit = {'main': x, 'sub': x} (선로 중심에서 거리, 방향 없음) 와 Sign.fit_note 에 넣는다.
  (Sign.pole 도) 단면에서 다시 구할 수 있는 값이라 프로젝트 파일에는 저장하지 않는다.
- 벽을 못 찾거나 거리가 WALL_RANGE 밖이면 fit 을 비우고(= 기본 오프셋) fit_failed 로 표시한다.
- 갱구처럼 노선 파일이 그 블록에 터널 단면을 놓지 않은 곳은 앞뒤 NEAR_BLOCKS 블록 안의 터널 단면을 쓴다.

토공 — 판 높이(레일면 기준)는 그대로 두고 기둥을 노반까지 늘인다 (Sign.pole, 기초는 기둥 아래를 따라간다)
- y 를 직접 넣었어도 그 높이에서 바닥까지 늘인다. 바닥이 기둥 아래보다 조금(POLE_SHORTEN 이내) 높으면 줄인다.
- 바닥이 없거나 POLE_EXTEND_MAX 보다 깊으면 템플릿 기둥 그대로 두고 fit_failed 로 표시한다.

교량 — 가장자리 난간 턱 바로 안쪽의 판(배수구 판·상판)에 세우고(x), 판 높이는 그대로 두고 기둥을 그 면까지 늘인다 (Sign.pole)
- 난간 파이프·방음판 같은 가는 물체는 빼고 가장 바깥의 좁은 윗면을 턱으로 본다 (structures.parapet).
- 기둥(기초가 있으면 기초)이 턱 안쪽 면에서 CURB_GAP 떨어지게 붙여 세운다 — 기둥 전체가 판 위에 올라간다.
- 턱 안쪽 면이 비스듬해 붙은 판이 없으면 턱 위에 세운다: 턱 가운데에 세우되, 난간이 있으면 기둥이 겹치지 않게 난간의 선로 쪽에 RAILING_GAP 띄워 세운다 (판도 선로 쪽으로 나와 있다).
  그러면 기둥 중심이 턱 밖으로 나갈 만큼 좁으면 턱 안쪽 끝에 세운다.
- 턱이 없는 상판이거나 x 를 직접 넣었으면 그 x 자리의 상판 윗면에 기둥만 맞춘다.
- 턱이 기둥 아래보다 POLE_SHORTEN 넘게 높으면(높은 방호벽 등) 맞추지 않고 ⚠ — y 를 턱 높이쯤으로 넣으면 맞춰진다.
"""
import math
from dataclasses import dataclass

from infrastructure.csvmesh import template_mesh
from infrastructure.mounting import POINT_HEIGHT
from infrastructure.parametric import POLE_TEXTURE
from project.structures import BLOCK, DECK_LOWEST, StructureSections, floor_height, has_roof, ledge, parapet, \
    railing, track_sides, wall_distance

TRACK_CLEARANCE = 2.1        # 선로 중심에서 이 안에 서면 차량과 부딪힐 수 있다 (직선 건축한계 반폭)
WALL_RANGE = (2.0, 6.0)      # 벽으로 믿는 거리. 더 멀면 옆 선로 너머의 벽이거나 정거장 등 특수 단면
NEAR_BLOCKS = 2
POLE_EXTEND_MAX = 3.0
POLE_SHORTEN = 0.3
RAILING_GAP = 0.005
CURB_GAP = 0.005
FOUNDATION_TOP = 0.41      # 이 높이 아래에만 있는 부품은 기초로 본다


@dataclass
class FitResult:
    fitted: int = 0          # 단면에 맞춘 표지판
    borrowed: int = 0        # 그중 가까운 블록의 터널 단면을 쓴 것
    failed: int = 0          # 터널인데 맞추지 못해 기본 오프셋을 쓰는 것
    poles: int = 0           # 기둥을 바닥에 맞춘 토공 표지판
    poles_borrowed: int = 0
    poles_failed: int = 0    # 바닥을 찾지 못해 기둥을 그대로 둔 것
    bridges: int = 0         # 난간 턱 안쪽 판(없으면 턱 위·상판)에 맞춘 교량 표지판
    bridges_borrowed: int = 0
    bridges_failed: int = 0

    def __str__(self):
        texts = []
        for name, done, near, failed, fallback in (
                ('터널 벽 자동 맞춤', self.fitted, self.borrowed, self.failed, '기본 오프셋 사용'),
                ('토공 기둥 바닥 맞춤', self.poles, self.poles_borrowed, self.poles_failed, '기둥 그대로'),
                ('교량 난간 맞춤', self.bridges, self.bridges_borrowed, self.bridges_failed, '기본 오프셋 사용')):
            if done or failed:
                texts.append(f'{name} {done}개' + (f' (경계라 가까운 단면 사용 {near}개)' if near else '')
                             + (f', ⚠ {fallback} {failed}개' if failed else ''))
        return ' · '.join(texts)


def plate_profile(sign, alignment_type: str) -> tuple:
    """템플릿의 높이별 가장 벽 쪽 x: ((y, x), ...). 템플릿은 왼쪽 설치 기준이라 -x 가 벽 쪽"""
    parts = template_mesh(sign.kind, alignment_type, sign.template) if alignment_type else []
    back = {}
    for part in parts:
        for x, y, *_ in part.vertices:
            y = round(y, 3)
            back[y] = min(back.get(y, math.inf), x)
    if not back:
        back = {POINT_HEIGHT.get(sign.design_point, 2.0): 0.0}
    return tuple(sorted(back.items()))


def fit_distance(walls, side: int, profile, y: float = 0.0, center: float = 0.0) -> float | None:
    """표지판의 어느 높이도 벽을 파고들지 않으면서 벽에 닿는 거리 (선로 중심 center 기준). 벽이 없으면 None.
    walls: 단면의 벽 선분 (StructureSections.walls_at)"""
    limits = []
    for height, back in profile:
        wall = wall_distance(walls, side, y + height, center)
        if wall is None:
            return None
        limits.append(wall + back)
    return min(limits)


def _nearby(station: float):
    """그 측점, 다음으로 가까운 앞뒤 블록의 측점"""
    start = math.floor(station / BLOCK + 1e-9) * BLOCK
    others = [start + n * BLOCK + (BLOCK if n < 0 else 0.0) + (-0.5 if n < 0 else 0.5)
              for n in range(-NEAR_BLOCKS, NEAR_BLOCKS + 1) if n]
    return [station] + sorted(others, key=lambda s: abs(s - station))


def fit_sign(sign, settings, sections: StructureSections) -> tuple[dict, str, bool]:
    """(fit, 설명, 가까운 단면을 썼는지)"""
    profile = plate_profile(sign, settings.alignment_type)
    y = sign.offset(settings.offset or {sign.structure: (0.0, 0.0)})[1]
    sides = track_sides(settings)
    reason = '터널 벽을 찾지 못함'
    for station in _nearby(sign.station):
        walls = sections.walls_at(station, sign.structure)
        fit = {t: fit_distance(walls, side, profile, y, center) for t, (side, center) in sides.items()}
        if any(d is None for d in fit.values()):
            continue
        fit = {t: round(d, 3) for t, d in fit.items()}
        bad = [d for d in fit.values() if not WALL_RANGE[0] <= d <= WALL_RANGE[1]]
        if bad:                  # 벽은 있는데 이상하다 — 옆 블록 값으로 덮지 않고 사용자에게 알린다
            reason = f'벽까지 {bad[0]:g}m 로 범위({WALL_RANGE[0]:g}~{WALL_RANGE[1]:g}m) 밖'
            break
        if station == sign.station:
            return fit, '터널 벽에 자동 맞춤', False
        return fit, f'터널 벽에 자동 맞춤 (이 자리에 단면이 없어 측점 {station:g} 의 단면 사용)', True
    return {}, f'{reason} — 기본 오프셋 사용', False


def _is_bridge(deck, sides) -> bool:
    return any(parapet(deck, side, center) for side, center in sides.values())


def fit_pole(sign, settings, sections: StructureSections) -> tuple[float | None, str, bool]:
    """(기둥을 늘일 길이, 설명, 가까운 단면을 썼는지). 바닥을 못 찾으면 길이 None"""
    offset = settings.offset or {sign.structure: (0.0, 0.0)}
    y = sign.offset(offset)[1]
    sides = track_sides(settings)
    reason = '토공 바닥을 찾지 못함'
    for station in _nearby(sign.station):
        if not sections.section_at(station, sign.structure):
            continue
        section = sections.scene_at(station, sign.structure)       # 대피선 노반이 더 높게 깔린 자리도 본다
        if has_roof(section):
            continue
        if station != sign.station and _is_bridge(sections.deck_at(station, sign.structure), sides):
            continue                            # 옆 블록의 교량 턱·상판을 토공 바닥으로 보지 않는다
        floors = [floor_height(section, center + side * sign.offset(offset, track)[0], y + POLE_SHORTEN)
                  for track, (side, center) in sides.items()]
        if any(f is None for f in floors):
            continue
        length = round(y - min(floors), 3)      # 복선은 오브젝트를 같이 쓰므로 깊은 쪽에 맞춘다 (다른 쪽은 묻힌다)
        if length > POLE_EXTEND_MAX:
            reason = f'바닥이 {length:g}m 아래로 한계({POLE_EXTEND_MAX:g}m)를 넘음'
            break
        near = '' if station == sign.station else f' (이 자리에 토공 단면이 없어 측점 {station:g} 의 단면 사용)'
        change = f'기둥을 {abs(length):g}m {"늘임" if length > 0 else "줄임"}' if length else '기둥 길이 그대로'
        return length, f'토공 바닥 y {y - length:g} 에 맞춰 {change}{near}', bool(near)
    return None, f'{reason} — 기둥 길이 그대로', False


def pole_radius(sign, alignment_type: str) -> float:
    """템플릿 기둥의 반지름 (기둥은 원점에 서고 조립할 때 맨 먼저 놓인다)"""
    pole = next((part for part in template_mesh(sign.kind, alignment_type, sign.template)
                 if part.texture == POLE_TEXTURE), None)
    return max(abs(v[0]) for v in pole.vertices) if pole else 0.0


def foot_size(sign, alignment_type: str) -> tuple[float, float]:
    """(턱 쪽, 선로 쪽) 으로 기둥·기초가 원점에서 나온 거리. 템플릿은 왼쪽 설치 기준이라 -x 가 턱 쪽"""
    radius = pole_radius(sign, alignment_type)
    xs = [v[0] for part in template_mesh(sign.kind, alignment_type, sign.template)
          if max(v[1] for v in part.vertices) <= FOUNDATION_TOP for v in part.vertices]
    return max([radius] + [-x for x in xs]), max([radius] + xs)


def _curb_position(section, side, center, curb, radius) -> float:
    inner, outer, _ = curb
    rail = railing(section, side, curb, center)
    middle = (inner + outer) / 2
    return middle if rail is None else max(min(middle, rail - radius - RAILING_GAP), inner)


def fit_bridge(sign, settings, sections: StructureSections) -> tuple[dict, float | None, str, bool]:
    """(fit, 기둥을 늘일 길이, 설명, 가까운 단면을 썼는지). 맞추지 못하면 길이 None"""
    offset = settings.offset or {sign.structure: (0.0, 0.0)}
    y = sign.offset(offset)[1]
    sides = track_sides(settings)

    def result(fit, tops, where, station):
        if max(tops) > y + POLE_SHORTEN:
            return {}, None, f'{where} 윗면이 y {max(tops):.2f} 로 기둥 아래보다 높음 — 기본 오프셋 사용', False
        length = round(y - min(tops), 3)        # 복선은 오브젝트를 같이 쓰므로 낮은 쪽에 맞춘다
        if length > POLE_EXTEND_MAX:
            return {}, None, f'{where} 윗면이 {length:g}m 아래로 한계({POLE_EXTEND_MAX:g}m)를 넘음', False
        change = f', 기둥 {abs(length):g}m {"늘임" if length > 0 else "줄임"}' if length else ''
        near = '' if station == sign.station else f' (이 자리에 교량 단면이 없어 측점 {station:g} 의 단면 사용)'
        return fit, length, f'{where}에 자동 맞춤{change}{near}', bool(near)

    if sign.x is None:
        for station in _nearby(sign.station):
            section = sections.section_at(station, sign.structure)
            if has_roof(section):
                continue
            deck = sections.deck_at(station, sign.structure)
            curbs = {t: parapet(deck, side, center) for t, (side, center) in sides.items()}
            if all(c and WALL_RANGE[0] <= (c[0] + c[1]) / 2 <= WALL_RANGE[1] for c in curbs.values()):
                back, front = foot_size(sign, settings.alignment_type)
                width = back + front + CURB_GAP
                ledges = {t: ledge(sections.deck_at(station, sign.structure), sides[t][0], curb, width, sides[t][1])
                          for t, curb in curbs.items()}
                if all(h is not None for h in ledges.values()):
                    fit = {t: round(curb[0] - back - CURB_GAP, 3) for t, curb in curbs.items()}
                    if min(fit.values()) >= WALL_RANGE[0]:
                        return result(fit, list(ledges.values()), '교량 난간 턱 안쪽 판', station)
                radius = pole_radius(sign, settings.alignment_type)
                fit = {t: round(_curb_position(section, *sides[t], curb, radius), 3) for t, curb in curbs.items()}
                return result(fit, [c[2] for c in curbs.values()], '교량 난간 턱', station)
    # 턱이 없거나 x 를 직접 넣었다: 지금 x 자리의 상판
    if not has_roof(sections.section_at(sign.station, sign.structure)):
        deck = sections.deck_at(sign.station, sign.structure)
        tops = [floor_height(deck, center + side * sign.offset(offset, t)[0], math.inf)
                for t, (side, center) in sides.items()]
        if all(t is not None and t >= DECK_LOWEST for t in tops):
            return result({}, tops, '교량 상판', sign.station)
    return {}, None, '교량 난간 턱을 찾지 못함 — 기본 오프셋 사용', False


def fit_signs(project, sections: StructureSections) -> FitResult:
    """프로젝트 전체의 터널(x)·토공(기둥)·교량(x, 기둥) 표지판을 다시 맞춘다"""
    result, settings = FitResult(), project.settings
    for sign in project.signs:
        sign.fit, sign.pole, sign.fit_note, sign.fit_failed = {}, 0.0, '', False
        if not sections.requested:
            continue
        if sign.structure == '터널' and settings.tunnel_fit and sign.x is None:
            sign.fit, sign.fit_note, borrowed = fit_sign(sign, settings, sections)
            sign.fit_failed = not sign.fit
            result.fitted += bool(sign.fit)
            result.borrowed += borrowed
            result.failed += sign.fit_failed
        elif sign.structure == '토공' and settings.pole_fit \
                and template_mesh(sign.kind, settings.alignment_type, sign.template):
            length, sign.fit_note, borrowed = fit_pole(sign, settings, sections)
            sign.fit_failed = length is None
            sign.pole = length or 0.0
            result.poles += length is not None
            result.poles_borrowed += borrowed
            result.poles_failed += sign.fit_failed
        elif sign.structure == '교량' and settings.bridge_fit \
                and template_mesh(sign.kind, settings.alignment_type, sign.template):
            sign.fit, length, sign.fit_note, borrowed = fit_bridge(sign, settings, sections)
            sign.fit_failed = length is None
            sign.pole = length or 0.0
            result.bridges += length is not None
            result.bridges_borrowed += borrowed
            result.bridges_failed += sign.fit_failed
    return result
