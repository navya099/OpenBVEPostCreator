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
        i = 1
        incoming = None  # 직전 구간의 마지막 기울기 = 이 구간에 들어오는 기울기
        for section in data:
            if not section:
                continue
            # BVC, EVC 추출
            # BVE pitch는 종곡선을 계단식 기울기로 나눠 적으므로 구간 첫 값은 이미 종곡선 안의 기울기다.
            # 진입 기울기는 직전 구간의 마지막 기울기(첫 구간이면 첫 값), 진출 기울기는 구간 마지막 값이다.
            bvc_staion, first_pitch = section[0]
            evc_staion, next_pitch = section[-1]
            prev_pitch = first_pitch if incoming is None else incoming
            incoming = next_pitch
            vip_staion = (evc_staion + bvc_staion) / 2

            # 종곡선 제원 계산
            vertical_length = evc_staion - bvc_staion  # 종곡선 길이
            # 종곡선 반경
            vertical_radius = calculate_vertical_curve_radius(vertical_length, prev_pitch, next_pitch)
            # 오목형 볼록형 판단
            seg = get_vertical_curve_type(prev_pitch, next_pitch)

            # 종곡선 여부 판단
            if len(section) < 3:
                isvcurve = False
            else:
                isvcurve = True
            vipdatas.append(VIPdata(
                VIPNO=i,
                isvcurve=isvcurve,
                seg=seg,
                vradius=vertical_radius,
                vlength=vertical_length,
                next_slope=next_pitch,
                prev_slope=prev_pitch,
                BVC_STA=bvc_staion,
                VIP_STA=vip_staion,
                EVC_STA=evc_staion
            )
            )
            i += 1

        return vipdatas