"""임의 위치 표지판(수동) 만들기

측점만 주면 나머지를 노선에서 채운다:
  - 표지 측점: 파정·역방향 반영 (생성과 같은 StationMapper)
  - 구조물: 구조물 엑셀에서 그 측점의 토공/교량/터널
  - 곡선표: 그 측점을 포함하는(없으면 가장 가까운) IP — 번호·곡선 제원·속도. 주요점은 그 IP 에서 가장 가까운 것
  - 기울기표: 같은 방식으로 VIP — 기울기·구배거리
  - 거리표: 표지 측점이 1000 의 배수면 km표, 아니면 m표
사용자가 고른 값(주요점, IP/VIP 번호, 구조물)이 있으면 그것을 쓴다.
"""
from curvepost.curve_util import cal_speed, get_curve_lines
from curvepost.preprocessor import CurvePreprocessor
from gradepost.pitch_util import get_vcurve_lines
from gradepost.preprocessor import VIPPreprocessor
from gradepost.profile_processor import ProfileProcessor
from model.sign import Sign
from project.project import POINTS, STRUCTURES

STATION_DIGITS = 3


def _span_distance(station: float, stations: list[float]) -> float:
    """측점에서 [처음, 끝] 구간까지 거리 (안이면 0)"""
    lo, hi = min(stations), max(stations)
    return max(lo - station, station - hi, 0.0)


class SignFactory:
    """한 프로젝트의 노선 데이터(IP·VIP·구조물·측점 변환)를 한 번 읽어 두고 수동 표지판을 만든다"""

    def __init__(self, project, generator_for):
        """generator_for(kind) → 그 종류의 제너레이터 (상태·측점 변환·구조물 읽기에 쓴다)"""
        self.project = project
        self._generator_for = generator_for
        self._cache = {}

    # ── 노선 데이터 (처음 쓸 때 읽는다) ─────────────────────────
    def _get(self, name, load):
        if name not in self._cache:
            self._cache[name] = load()
        return self._cache[name]

    def mapper(self):
        return self._get('mapper', lambda: self._generator_for('거리표').station_mapper())

    def structures(self):
        def load():
            if not self.project.inputs.structure_excel_path:
                return None
            return self._generator_for('거리표').load_structures()
        return self._get('structures', load)

    def ipdatas(self):
        def load():
            path = self._alignment_path()
            builder = CurvePreprocessor.get_builder(path)
            return [ip for ip in builder.build(builder.preprocess(path)) if get_curve_lines(ip)]
        return self._get('ip', load)

    def vipdatas(self):
        def load():
            path = self._alignment_path()
            builder = VIPPreprocessor.get_builder(path)
            return builder.build(builder.preprocess(path))
        return self._get('vip', load)

    def _alignment_path(self):
        path = self.project.inputs.alignment_path
        if not path:
            raise ValueError('선형 파일이 지정되지 않았습니다.')
        return path

    # ── 표지판 ──────────────────────────────────────────────────
    def structure_at(self, station: float) -> str:
        sp = self.structures()
        if sp is None:
            return STRUCTURES[0]
        return sp.define_bridge_tunnel_at_station(self.mapper().structure_station(station))

    def label_of(self, station: float) -> float:
        return round(self.mapper().label(station), STATION_DIGITS)

    def nearest_ip(self, station: float, no: int | None = None):
        ips = self.ipdatas()
        if not ips:
            raise ValueError('선형에 곡선(IP)이 없습니다.')
        if no:
            found = [ip for ip in ips if ip.IPNO == no]
            if not found:
                raise ValueError(f'IP{no} 가 없습니다.')
            return found[0]
        return min(ips, key=lambda ip: _span_distance(station, [s for _, s in get_curve_lines(ip)]))

    def nearest_vip(self, station: float, no: int | None = None) -> int:
        """VIP 목록에서의 위치 (구배거리 계산에 앞뒤 VIP 가 필요하다)"""
        vips = self.vipdatas()
        if not vips:
            raise ValueError('선형에 VIP 가 없습니다.')
        if no:
            found = [i for i, v in enumerate(vips) if v.VIPNO == no]
            if not found:
                raise ValueError(f'VIP{no} 가 없습니다.')
            return found[0]
        return min(range(len(vips)),
                   key=lambda i: _span_distance(station, [s for _, s in get_vcurve_lines(vips[i])]))

    def make(self, kind: str, station: float, point: str | None = None, no: int | None = None,
             structure: str | None = None, x: float | None = None, y: float | None = None) -> Sign:
        """수동 표지판 한 개. point·no·structure 를 비우면(None) 노선에서 정한다."""
        station = round(float(station), STATION_DIGITS)
        if point is not None and point not in POINTS[kind]:
            raise ValueError(f'{kind} 주요점이 아닙니다: {point}')
        if structure is not None and structure not in STRUCTURES:
            raise ValueError(f'구조물이 아닙니다: {structure}')
        mapper = self.mapper()
        label = self.label_of(station)
        structure = structure or self.structure_at(station)
        params, number = {}, 0
        if kind == '거리표':
            point = point or ('km표' if round(label) % 1000 == 0 else 'm표')
        elif kind == '곡선표':
            ip = self.nearest_ip(station, no)
            number = ip.IPNO
            if point is None:
                design, _ = min(get_curve_lines(ip), key=lambda line: abs(line[1] - station))
                point = mapper.curve_type(design)
            params = {'ip': ip, 'speed': int(cal_speed(ip.radius))}
        else:
            vips = self.vipdatas()
            i = self.nearest_vip(station, no)
            vip = vips[i]
            number = vip.VIPNO
            if point is None:
                design, _ = min(get_vcurve_lines(vip), key=lambda line: abs(line[1] - station))
                point = mapper.vip_type(design)
            prev_slope, next_slope = mapper.slopes(vip.prev_slope, vip.next_slope)
            params = {'vip': vip, 'prev_slope': prev_slope, 'next_slope': next_slope,
                      'distance': ProfileProcessor._distance_to_next_vip(vips, i, mapper.is_reverse)}
        return Sign(kind, station=station, label_station=label, point=point,
                    design_point=self.project.design_point_of(kind, point), no=number, structure=structure,
                    x=x, y=y, params=params, source='manual')
