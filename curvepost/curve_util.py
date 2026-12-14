from enum import Enum

class CurveDirection(Enum):
    LEFT = '좌향'
    RIGHT = '우향'


#1. 곡선 구간(Line) 생성 분리
def get_curve_lines(ip) -> list[list]:
    if ip.curvetype == '원곡선':
        return [['BC', ip.BC_STA], ['EC', ip.EC_STA]]
    elif ip.curvetype == '완화곡선':
        return [['SP', ip.SP_STA], ['PC', ip.PC_STA], ['CP', ip.CP_STA], ['PS', ip.PS_STA]]
    return []

def cant_to_mm(cant: float) -> float:
    """곡선 정보 파일의 캔트를 mm로.

    곡선 정보(curve_info) 파일은 캔트를 m 단위(0.14 = 140mm)로 적는다.
    BVE 노선 파일(.curve R;140)처럼 mm로 적힌 값(1 이상)은 그대로 둔다 — 실제 캔트는 1m를 넘지 않는다.
    """
    cant = abs(cant)
    return round(cant * 1000, 1) if cant < 1 else cant


def format_cant(cant: float) -> str:
    """곡선표에 적는 캔트 글자 (mm, 정수)"""
    return str(int(round(cant)))


def cal_speed(radius: float) -> float:
    return (radius * 160 / 11.8) ** 0.5

