"""터널 표지판 x 자동 맞춤 — 그 측점의 터널 단면에서 벽까지 거리를 재서 표지판 뒷면을 벽에 붙인다 (Qt 없음)

- 대상: 구조물이 터널이고 x 를 직접 넣지 않은 표지판 (Sign.x 가 None). 직접 넣은 x 는 그대로 쓴다.
- 결과는 Sign.fit = {'main': x, 'sub': x} (선로 중심에서 거리, 방향 없음) 와 Sign.fit_note 에 넣는다.
  단면에서 다시 구할 수 있는 값이라 프로젝트 파일에는 저장하지 않는다.
- 벽을 못 찾거나 거리가 WALL_RANGE 밖이면 fit 을 비우고(= 기본 오프셋) fit_failed 로 표시한다.
- 갱구처럼 노선 파일이 그 블록에 터널 단면을 놓지 않은 곳은 앞뒤 NEAR_BLOCKS 블록 안의 터널 단면을 쓴다.
"""
import math
from dataclasses import dataclass

from infrastructure.csvmesh import template_mesh
from infrastructure.mounting import POINT_HEIGHT
from project.structures import BLOCK, StructureSections, wall_distance

WALL_RANGE = (2.0, 6.0)      # 벽으로 믿는 거리. 더 멀면 옆 선로 너머의 벽이거나 정거장 등 특수 단면
NEAR_BLOCKS = 2


@dataclass
class FitResult:
    fitted: int = 0          # 단면에 맞춘 표지판
    borrowed: int = 0        # 그중 가까운 블록의 터널 단면을 쓴 것
    failed: int = 0          # 터널인데 맞추지 못해 기본 오프셋을 쓰는 것

    def __str__(self):
        near = f' (갱구 등 가까운 터널 단면 사용 {self.borrowed}개)' if self.borrowed else ''
        fail = f', ⚠ 기본 오프셋 사용 {self.failed}개' if self.failed else ''
        return f'터널 벽 자동 맞춤 {self.fitted}개{near}{fail}'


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


def track_sides(settings) -> dict:
    """{선로: (설치 방향, 본선 기준 선로 중심 x)}"""
    direction = settings.track_direction or {}
    sides = {'main': (direction.get('main') or -1, 0.0)}
    if settings.track_mode == 'double':
        side = direction.get('sub') or -sides['main'][0]
        sides['sub'] = (side, side * settings.track_distance)
    return sides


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


def fit_signs(project, sections: StructureSections) -> FitResult:
    """프로젝트 전체의 터널 표지판을 다시 맞춘다"""
    result = FitResult()
    active = project.settings.tunnel_fit and sections.requested
    for sign in project.signs:
        sign.fit, sign.fit_note, sign.fit_failed = {}, '', False
        if not active or sign.structure != '터널' or sign.x is not None:
            continue
        sign.fit, sign.fit_note, borrowed = fit_sign(sign, project.settings, sections)
        sign.fit_failed = not sign.fit
        result.fitted += bool(sign.fit)
        result.borrowed += borrowed
        result.failed += sign.fit_failed
    return result
