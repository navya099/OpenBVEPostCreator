"""선형 기하: 측점 → 선로 좌표·방향, 표지판 설치 위치 (뷰포트용, Qt 없음)

bve_alignment.txt (bveparser) 좌표:
    X = BVE 월드 x, Y = BVE 월드 z (진행 방향 쪽 평면 좌표), Z = 높이(레일면), Bearing = atan2(dY, dX) [rad]
    height = 레일면 - 지면 (BVE .height)
선로 좌표계 (BVE .freeobj): x = 오른쪽(+), y = 위, z = 진행 방향.
평면에서 진행 방향 d = (cos b, sin b) 이면 오른쪽은 (sin b, -cos b) (BVE 는 왼손 좌표계).

표지판 템플릿은 원점 = 기둥 아래 가운데, 선로 왼쪽 기준(선로 중심이 +x)으로 만든다.
.freeobj x = 방향(-1 왼쪽, +1 오른쪽) × 오프셋 x, y = 오프셋 y, 회전 = 0(왼쪽) / 180(오른쪽).
"""
import math
from bisect import bisect_right
from dataclasses import dataclass

from common.alignment import AlignmentRow, is_alignment, parse_alignment
from common.bve_syntax import rotation_for
from common.file_io import try_read_file
from infrastructure.structuresystem import StructureProcessor


@dataclass(frozen=True)
class Frame:
    """한 측점의 선로 좌표계 (평면 X·Y, 높이 Z)"""
    x: float
    y: float
    z: float
    bearing: float          # rad, 평면 진행 방향
    ground: float           # 지면 높이

    @property
    def forward(self):
        return math.cos(self.bearing), math.sin(self.bearing)

    @property
    def right(self):
        return math.sin(self.bearing), -math.cos(self.bearing)

    def to_world(self, tx: float, ty: float, tz: float = 0.0):
        """선로 좌표 (오른쪽 x, 위 y, 진행 z) → 월드 (X, Y, Z)"""
        (fx, fy), (rx, ry) = self.forward, self.right
        return self.x + rx * tx + fx * tz, self.y + ry * tx + fy * tz, self.z + ty


@dataclass(frozen=True)
class Placement:
    """표지판 하나의 설치 (선로 하나당 하나 — 복선이면 둘)"""
    track: str              # main | sub
    frame: Frame            # 설치 측점의 선로 좌표계 (복선 상선은 상선 중심으로 옮긴 것)
    x: float                # .freeobj x (선로 기준, 오른쪽 +)
    y: float                # .freeobj y
    rotation: float         # .freeobj 회전 (도)

    @property
    def world(self):
        """템플릿 원점(기둥 아래)의 월드 좌표"""
        return self.frame.to_world(self.x, self.y)

    def local_to_track(self, lx, ly, lz):
        """템플릿 좌표 → 선로 좌표 (회전 후 x·y 만큼 이동)"""
        a = math.radians(self.rotation)
        c, s = math.cos(a), math.sin(a)
        return self.x + lx * c + lz * s, self.y + ly, -lx * s + lz * c

    def local_to_world(self, lx, ly, lz):
        return self.frame.to_world(*self.local_to_track(lx, ly, lz))


class TrackGeometry:
    def __init__(self, rows: list[AlignmentRow]):
        if len(rows) < 2:
            raise ValueError('선형 파일에 측점이 두 개 이상 있어야 합니다.')
        self.rows = rows
        self.stations = [r.station for r in rows]
        # 방위각은 연속이 되도록 펼친다 (보간할 때 ±π 경계에서 튀지 않게)
        self.bearings = []
        prev = None
        for r in rows:
            b = r.bearing
            if prev is not None:
                while b - prev > math.pi:
                    b -= 2 * math.pi
                while b - prev < -math.pi:
                    b += 2 * math.pi
            self.bearings.append(b)
            prev = b

    @classmethod
    def from_path(cls, path: str) -> 'TrackGeometry | None':
        """bve_alignment.txt 가 아니면 (예전 정보 파일 등 좌표 없음) None"""
        if not path or not path.lower().endswith('.txt'):
            return None
        rows = try_read_file(path)
        if not is_alignment(rows):
            return None
        return cls(parse_alignment(rows))

    @property
    def start(self) -> float:
        return self.stations[0]

    @property
    def end(self) -> float:
        return self.stations[-1]

    def frame(self, station: float) -> Frame:
        """측점의 좌표계. 블록 사이는 선형 보간, 범위 밖은 끝 방향으로 연장."""
        i = min(max(bisect_right(self.stations, station) - 1, 0), len(self.rows) - 2)
        a, b = self.rows[i], self.rows[i + 1]
        t = (station - a.station) / (b.station - a.station)
        ba, bb = self.bearings[i], self.bearings[i + 1]
        if t < 0 or t > 1:      # 연장: 끝 블록의 방향으로 직선
            edge, bearing = (a, ba) if t < 0 else (b, bb)
            d = station - edge.station
            return Frame(edge.x + math.cos(bearing) * d, edge.y + math.sin(bearing) * d,
                         edge.z + edge.pitch * d, bearing, edge.z - edge.height)
        lerp = lambda u, v: u + (v - u) * t
        return Frame(lerp(a.x, b.x), lerp(a.y, b.y), lerp(a.z, b.z), lerp(ba, bb),
                     lerp(a.z - a.height, b.z - b.height))

    def nearest_station(self, x: float, y: float) -> tuple[float, float]:
        """평면 점에서 가장 가까운 선로 위 측점과 그 거리 (블록 사이 직선에 수직으로 내려 찾는다)"""
        best = (math.inf, self.start)
        for a, b in zip(self.rows, self.rows[1:]):
            dx, dy = b.x - a.x, b.y - a.y
            length2 = dx * dx + dy * dy
            t = 0.0 if length2 == 0 else min(max(((x - a.x) * dx + (y - a.y) * dy) / length2, 0.0), 1.0)
            px, py = a.x + dx * t, a.y + dy * t
            d = math.hypot(x - px, y - py)
            if d < best[0]:
                best = (d, a.station + (b.station - a.station) * t)
        return best[1], best[0]

    def polyline(self, start: float | None = None, end: float | None = None, track_offset: float = 0.0):
        """선로 중심선 (X 목록, Y 목록, Z 목록, 측점 목록). track_offset: 오른쪽으로 평행 이동"""
        xs, ys, zs, sts = [], [], [], []
        for r, b in zip(self.rows, self.bearings):
            if (start is not None and r.station < start) or (end is not None and r.station > end):
                continue
            xs.append(r.x + math.sin(b) * track_offset)
            ys.append(r.y - math.cos(b) * track_offset)
            zs.append(r.z)
            sts.append(r.station)
        return xs, ys, zs, sts

    def placements(self, sign, settings, sub_center: float | None = None) -> list[Placement]:
        """표지판의 실제 설치 (단선 1개, 복선은 하선·상선 2개) — .freeobj 구문과 같은 규칙
        sub_center: 그 측점의 상선 중심 x (본선 기준, 노선 파일의 .rail). 없으면 설정한 선로 중심 간격"""
        offset = settings.offset or {}
        if sign.structure not in offset:
            offset = {sign.structure: (0.0, 0.0)}
        frame = self.frame(sign.station)
        out = []
        tracks = ('main', 'sub') if settings.track_mode == 'double' else ('main',)
        for track in tracks:
            direction = (settings.track_direction or {}).get(track) or -1
            dx, dy = sign.offset(offset, track)
            f = frame
            if track == 'sub':
                center = direction * settings.track_distance if sub_center is None else sub_center
                f = Frame(*frame.to_world(center, 0.0)[:2], frame.z,
                          frame.bearing, frame.ground)
            out.append(Placement(track, f, direction * dx, dy, rotation_for(direction)))
        return out


def structure_spans(path: str, station_offset: float = 0.0) -> dict:
    """{'교량': [(시작, 끝), ...], '터널': [...]} — 노선 측점 (보정 반영)"""
    if not path:
        return {'교량': [], '터널': []}
    sp = StructureProcessor(path, station_offset=station_offset)
    sp.find_structure_section()
    return {'교량': [(s.origin_sta, e.origin_sta) for s, e in sp.structure_list['bridge']],
            '터널': [(s.origin_sta, e.origin_sta) for s, e in sp.structure_list['tunnel']]}
