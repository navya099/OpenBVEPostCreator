from curvepost.curve_util import cal_speed

# 곡선 주요점 → 도시철도 곡선표 표기
#   SP(완화곡선 시점)=BTC, PC(원곡선 시점)=BCC, CP(원곡선 종점)=ECC, PS(완화곡선 종점)=ETC
METRO_CURVE_TYPES = {
    'SP': 'BTC', 'PC': 'BCC', 'CP': 'ECC', 'PS': 'ETC',
    'BC': 'BC', 'EC': 'EC',
}

# 속도제한표를 붙이는 지점(원곡선 시작)과 기준 속도(km/h)
SPEED_LIMIT_TYPES = ('BC', 'BCC')
SPEED_LIMIT_THRESHOLD = 120


def to_metro_curve_type(curve_type: str) -> str:
    try:
        return METRO_CURVE_TYPES[curve_type]
    except KeyError:
        raise ValueError(f"도시철도 곡선표에서 지원하지 않는 곡선 종류: {curve_type}") from None


def needs_speed_limit(curve_type: str, speed: float) -> bool:
    """원곡선 시작점(BC/PC)이고 곡선 제한속도가 기준 미만이면 속도제한표를 붙인다."""
    return to_metro_curve_type(curve_type) in SPEED_LIMIT_TYPES and speed < SPEED_LIMIT_THRESHOLD


def transition_length(ip, curve_type: str) -> int | None:
    """완화곡선 시점(SP)/종점(PS)에 표기할 완화곡선장(TCL). 그 외 지점은 None."""
    if ip.curvetype != '완화곡선':
        return None
    if curve_type == 'SP':
        return int(ip.PC_STA - ip.SP_STA)  # 진입 완화곡선
    if curve_type == 'PS':
        return int(ip.PS_STA - ip.CP_STA)  # 진출 완화곡선
    return None


class CurveCalculator:
    cal_speed = staticmethod(cal_speed)

    @staticmethod
    def cal_cant(speed: float, radius: float, original_cant: float) -> float:
        if original_cant == 0:
            value = 11.8 * (speed ** 2) / radius
            return min(value, 160)
        return original_cant

    @staticmethod
    def cal_slack(radius: float) -> float:
        slack = 2400 / radius
        return slack - 5 if slack >= 30 else slack
