import statistics

from common.file_io import try_read_file
from gradepost.pitch_util import calculate_vertical_curve_radius, get_vertical_curve_type

from gradepost.vip_builder import VIPDATABuilder
from model.grade.vipdata import VIPdata


class BVEVIPDATABuilder(VIPDATABuilder):
    """BVE용 VIP빌더"""
    def preprocess(self, data):
        """전처리 메서드"""
        from gradepost.preprocessor import VIPPreprocessor
        lines = try_read_file(data)
        lines = VIPPreprocessor.remove_duplicate_pitch(lines)
        return VIPPreprocessor.create_sections(lines)

    # 핵심로직(클래스화로 구조변경)
    def build(self, data) -> list[VIPdata]:
        """
        주어진 종단 기울기 구간 데이터를 기반으로 VIP(Vertical Inflection Point) 정보를 생성합니다.

        각 구간은 시작점(BVC)과 끝점(EVC)을 기준으로 종곡선 제원을 계산하고,
        종곡선의 반경, 길이, 형태(오목/볼록)를 판별하여 VIPdata 객체로 반환합니다.

        Parameters:
            data: list[list[tuple[float, float]]]
                - 각 구간은 (station, slope) 튜플의 리스트로 구성되며,
                  station은 거리값(m), slope는 기울기(m/m)입니다.
                - 예: [[(1000.0, -0.025), (1100.0, 0.005)], [(1200.0, 0.005), (1300.0, -0.010)]]
        Returns:
            list[VIPdata]: VIPdata 객체들의 리스트
                - 각 VIPdata는 하나의 종곡선 구간에 대한 정보를 담고 있습니다.

        Notes:
            - 내부적으로 calculate_vertical_curve_radius() 및 get_vertical_curve_type()을 호출하여
              반지름과 곡선 유형을 결정합니다.
            - slope는 m/m 단위를 사용해야 하며, ‰ 단위일 경우 외부에서 변환이 필요합니다.
        """
        vipdatas: list[VIPdata] = []
        incoming = None  # 직전 기울기 = 다음 변화점에 들어오는 기울기
        for section in data:
            if not section:
                continue
            for part in self.split_section(section, incoming):
                vipdatas.append(self._vipdata(len(vipdatas) + 1, part, incoming))
                incoming = part[-1][1]
        return vipdatas

    @staticmethod
    def split_section(section, incoming):
        """한 구간(75m 안에 이어진 기울기 변화점들)을 종곡선/기울기 변화점 단위로 나눈다.

        BVE pitch는 종곡선을 계단식 기울기로 적는다. 종곡선이라면 마지막(진출 기울기) 전의 값들이 모두
        진입 기울기와 진출 기울기 **사이**에 있어야 한다 (변화점 2개, 즉 계단 1개짜리 짧은 종곡선 포함).
        첫 값이 그 범위를 벗어나면 그 점은 종곡선 없이 기울기만 바뀌는 변화점으로 떼어 내고 나머지를 다시 본다.
        """
        section = list(section)
        if incoming is None:  # 파일 첫 변화점: 진입 기울기를 모르므로 단독 변화점
            incoming = section[0][1]
            parts, section = [section[:1]], section[1:]
        else:
            parts = []
        while len(section) >= 2:
            outgoing = section[-1][1]
            lo, hi = sorted((incoming, outgoing))
            if all(lo < pitch < hi for _, pitch in section[:-1]):
                break
            parts.append(section[:1])
            incoming, section = section[0][1], section[1:]
        if section:
            parts.append(section)
        return parts

    @staticmethod
    def curve_ends(part, incoming) -> tuple[float, float]:
        """계단식 기울기 구간에서 BVC, EVC 측점을 구한다.

        BVE pitch 를 만드는 방식이 두 가지다 (호남고속 샘플 기준).
        - 구간 평균: 계단값이 [s, s+25] 구간의 평균 기울기 → 첫/마지막 계단이 일부만 진행
          (첫 계단 진행분 + 마지막 계단 남은분 ≈ 계단 1개). BVC = 첫 계단 측점, EVC = 마지막 측점.
        - 점 샘플: 계단값이 그 측점의 기울기 → 첫 계단이 이미 한 계단(25/R) 진행해 있다.
          BVC 는 첫 계단보다 진행분만큼 앞, EVC 는 마지막 계단 + 남은분. 이걸 무시하면 L 이 25m 짧아져
          R=25000 이 22917 등으로 나온다.
        """
        bvc, evc = part[0][0], part[-1][0]
        if incoming is None or len(part) < 3:
            return bvc, evc
        outgoing = part[-1][1]
        pitches = [pitch for _, pitch in part[:-1]]
        step = statistics.median(abs(b - a) for a, b in zip(pitches, pitches[1:]))
        if step == 0:
            return bvc, evc
        f0 = abs(pitches[0] - incoming) / step  # 첫 계단이 진입 기울기에서 진행한 계단 수
        f1 = abs(outgoing - pitches[-1]) / step  # 마지막 계단에서 진출 기울기까지 남은 계단 수
        # 점 샘플이면 BVC 가 측점 격자 위라 첫 계단이 정확히 한 계단 진행해 있다.
        # 마지막 남은분은 한 계단 이하 (넘으면 급변이 섞인 구간), 둘 합은 1을 확실히 넘는다.
        point_sampled = abs(f0 - 1) <= 0.05 and f1 <= 1.05 and f0 + f1 >= 1.4
        if not point_sampled:
            return bvc, evc  # 구간 평균 방식
        gap = part[1][0] - part[0][0]
        return round(bvc - gap * f0, 3), round(part[-2][0] + gap * f1, 3)

    @staticmethod
    def _vipdata(no, part, incoming) -> VIPdata:
        """part: 단독 변화점([점]) 또는 종곡선(계단식 기울기 점들)"""
        first_pitch = part[0][1]
        next_pitch = part[-1][1]
        prev_pitch = first_pitch if incoming is None else incoming
        isvcurve = len(part) >= 2
        bvc_staion, evc_staion = BVEVIPDATABuilder.curve_ends(part, incoming) if isvcurve else (part[0][0],) * 2
        vertical_length = evc_staion - bvc_staion
        return VIPdata(
            VIPNO=no,
            isvcurve=isvcurve,
            seg=get_vertical_curve_type(prev_pitch, next_pitch),
            vradius=calculate_vertical_curve_radius(vertical_length, prev_pitch, next_pitch),
            vlength=vertical_length,
            next_slope=next_pitch,
            prev_slope=prev_pitch,
            BVC_STA=bvc_staion,
            VIP_STA=(evc_staion + bvc_staion) / 2,
            EVC_STA=evc_staion,
        )
