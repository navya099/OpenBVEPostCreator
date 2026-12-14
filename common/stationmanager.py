from dataclasses import dataclass

class StationManager:
    """측점 관리 클래스"""
    @staticmethod
    def to_reverse_station(forward_end, reverse_start, station):
        """
        정방향 측점을 역방향 측점으로 변환
        전제: 정/역 노선 길이가 동일함
        """
        return reverse_start + forward_end - station

    @staticmethod
    def operational_range(start, end, brokenchain=0.0, is_reverse=False, reverse_start=0.0):
        """설계 시작/끝 지점의 운영측점 (표지판에 적히는 측점)

        정방향: 운영 = 설계 + 파정
        역방향: 운영 = 역방향 시작 측점 + 설계 끝 - 설계 (파정 미사용)
        Returns:
            (설계 시작 지점의 운영측점, 설계 끝 지점의 운영측점)
        """
        if is_reverse:
            return (StationManager.to_reverse_station(end, reverse_start, start),
                    StationManager.to_reverse_station(end, reverse_start, end))
        bc = brokenchain or 0.0
        return start + bc, end + bc

    @staticmethod
    def apply_brokenchain(origin_station, brokenchain):
        """측점에 파정 적용"""
        return origin_station + brokenchain

    @staticmethod
    def get_origin_station(station , brokenchain):
        """파정 적용된 측점으로부터 원래 측점 얻기"""
        return station - brokenchain

    @staticmethod
    def is_within(start: float, end: float, station: float) -> bool:
        """station이 start~end 구간 안에 있는지 확인"""
        return start <= station <= end

    @staticmethod
    def distance(station1: float, station2: float) -> float:
        """두 측점 사이 거리"""
        return abs(station2 - station1)

    @staticmethod
    def reverse_with_brokenchain(forward_end: float, reverse_start: float, station: float, brokenchain: float) -> float:
        """정방향 측점을 역방향 파정 측점으로 변환"""
        return StationManager.apply_brokenchain(
            StationManager.to_reverse_station(forward_end, reverse_start, station),
            brokenchain
        )

    @staticmethod
    def format_distance(number: float, display_type: str = "+") -> str:
        """
        거리/측점을 포맷 (예: 1234.56 → 1+234.56)

        Args:
            number: 거리 값 (m 단위)
            display_type: km와 m 사이 구분자, 기본 '+'
        """
        negative = number < 0
        number = abs(number)

        km = int(number // 1000)
        m = number % 1000

        formatted_distance = f"{km}{display_type}{m:06.2f}"
        if negative:
            formatted_distance = "-" + formatted_distance

        return formatted_distance



# 역방향에서 운영 방향으로 볼 때 바뀌는 주요점 이름 (시점 ↔ 종점)
REVERSE_CURVE_TYPES = {'SP': 'PS', 'PS': 'SP', 'PC': 'CP', 'CP': 'PC', 'BC': 'EC', 'EC': 'BC'}
REVERSE_VIP_TYPES = {'BVC': 'EVC', 'EVC': 'BVC', 'VIP': 'VIP'}


@dataclass(frozen=True)
class StationMapper:
    """설계측점 → 표지판(운영) 측점·주요점 이름 변환

    - 오브젝트 위치는 항상 설계측점이다. 이 클래스는 표지판에 적히는 값만 바꾼다.
    - 정방향: 운영측점 = 설계 + 파정, 주요점·기울기 그대로
    - 역방향: 운영측점 = 역방향 시작 측점 + 설계 끝 - 설계 (파정 미사용),
      운영 방향으로 보면 시점·종점이 뒤바뀌고(SP↔PS, PC↔CP, BC↔EC, BVC↔EVC) 기울기 부호가 반대다.
    """
    brokenchain: float = 0.0
    is_reverse: bool = False
    forward_end: float = 0.0
    reverse_start: float = 0.0

    def label(self, design_sta: float) -> float:
        """표지판에 적히는 측점 (운영측점)"""
        if self.is_reverse:
            return StationManager.to_reverse_station(self.forward_end, self.reverse_start, design_sta)
        return design_sta + (self.brokenchain or 0.0)

    def structure_station(self, design_sta: float) -> float:
        """구조물 판정에 쓰는 측점 (구조물 엑셀은 설계측점, 정방향에서만 파정을 같이 더해 둔다)"""
        return design_sta if self.is_reverse else design_sta + (self.brokenchain or 0.0)

    def curve_type(self, design_type: str) -> str:
        """설계 방향 곡선 주요점 → 표지판(운영 방향) 주요점"""
        return REVERSE_CURVE_TYPES.get(design_type, design_type) if self.is_reverse else design_type

    def vip_type(self, design_type: str) -> str:
        return REVERSE_VIP_TYPES.get(design_type, design_type) if self.is_reverse else design_type

    def slopes(self, prev_slope: float, next_slope: float) -> tuple[float, float]:
        """설계 방향 (진입, 진출) 기울기 → 운영 방향 (진입, 진출) 기울기"""
        if self.is_reverse:
            return -next_slope, -prev_slope
        return prev_slope, next_slope
