import math

from common.stationmanager import StationManager
from kmpost.typeresolver import KMPostTypeResolver
from model.stationdata import StationData

# 파정 보정 후 생기는 부동소수 오차(예: 123345.34000000001) 정리용 자릿수
STATION_PRECISION = 4


class KMObjectBuilder:
    """KM포스트 빌더

    측점 규칙 (myopenbveroutes 샘플 노선 기준):
      - 오브젝트 위치(origin_sta)는 노선 파일과 같은 **설계측점**이다.
        BVE 안에서의 측점 맞춤은 route.csv의 ``$Include(파일:오프셋)`` 이 담당한다.
      - 표지판 글자(after_sta)는 **운영측점**이다.
        * 정방향: 운영 = 설계 + 파정(brokenchain)
        * 역방향: 운영 = reverse_start + last_block - 설계 (파정 값은 쓰지 않음)
      - 표지판은 운영측점 기준 interval 배수 지점에 [시작, 끝) 범위로 설치한다.
    """
    def __init__(self, start_block, last_block, structure_processor, alignmenttype, offset, interval,
                 reverse_start, is_reverse, brokenchain=0.0, reverse_end=None):
        self.start_block = start_block
        self.last_block = last_block
        # 역방향 기준 설계 끝 측점 (구간만 생성할 때도 노선 끝 기준). 없으면 last_block
        self.reverse_end = last_block if reverse_end is None else reverse_end
        self.structure_processor = structure_processor
        self.alignmenttype = alignmenttype
        self.offset = offset
        self.interval = interval
        self.reverse_start = reverse_start
        self.is_reverse = is_reverse
        # 역방향은 reverse_start가 운영측점을 정하므로 파정을 겹쳐 적용하지 않는다
        self.brokenchain = 0.0 if is_reverse else (brokenchain or 0.0)

    def run(self):
        result = []

        if self.is_reverse:#역방향
            #구조물 측점 역방향을 after에 적용
            self.structure_processor.apply_after_station_to_structure(self.reverse_start, self.reverse_end)
            # 구조물 측점 시작 끝은 역방향에서는 반대임 뒤짒기
            self.structure_processor.reverse()

        # 운영측점(표지판 글자) 기준 범위
        label_start, label_end = sorted((self.to_label(self.start_block), self.to_label(self.last_block)))

        first = math.ceil(round(label_start / self.interval, 9))
        last = math.ceil(round(label_end / self.interval, 9))  # label_end 미포함
        for i in range(first, last):
            stadata = self.create_station_data(i * self.interval)
            structure, post_type = self.get_structure_and_post_type(stadata.after_sta)
            if not post_type:
                continue
            result.append([stadata, post_type, structure])

        return result

    def to_label(self, design_sta):
        """설계측점 → 운영측점"""
        if self.is_reverse:
            return StationManager.to_reverse_station(self.reverse_end, self.reverse_start, design_sta)
        return design_sta + self.brokenchain

    def to_design(self, label_sta):
        """운영측점 → 설계측점 (to_label의 역변환)"""
        if self.is_reverse:
            # 역변환 공식이 자기 자신과 같다
            return StationManager.to_reverse_station(self.reverse_end, self.reverse_start, label_sta)
        return label_sta - self.brokenchain

    def create_station_data(self, label_sta):
        design_sta = round(self.to_design(label_sta), STATION_PRECISION)
        return StationData(origin_sta=design_sta, after_sta=label_sta)

    def get_structure_and_post_type(self, sta):
        structure = self.structure_processor.define_bridge_tunnel_at_station(sta)
        post_type = KMPostTypeResolver.resolve(sta, interval=self.interval)
        return structure, post_type
