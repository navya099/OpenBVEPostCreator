"""BVE 선형 파일(bve_alignment.txt) 읽기

bveparser(navya099/bveparser) 가 루트를 파싱해 블록(25m)마다 한 줄씩 쓴 파일:

    측점,X,Y,Z,Bearing,Radius,Cant,Pitch,height
    0.0,204172.185,553320.439,19.55,1.0121278035279897,0.0,0.0,0.0,1.0

- 측점: 루트 측점(m, 블록 시작)
- X, Y: 평면 좌표, Z: 높이
- Bearing: 방위각(rad), Radius: 곡선반경(m, 좌향 -), Cant: 캔트(m), Pitch: 기울기(m/m), height: 레일 높이(.Height)

곡선표는 (측점, 반경, 캔트), 기울기표는 (측점, 기울기) 를 쓴다 — 예전 curve_info.txt / pitch_info.txt 와 같은 값.
예전 두 파일도 그대로 읽는다 (머리줄이 없으면 예전 형식).
"""
from dataclasses import dataclass

from common.file_io import try_read_file

HEADER = ('측점', 'X', 'Y', 'Z', 'Bearing', 'Radius', 'Cant', 'Pitch', 'height')


@dataclass(frozen=True)
class AlignmentRow:
    station: float
    x: float
    y: float
    z: float
    bearing: float
    radius: float
    cant: float
    pitch: float
    height: float


def is_alignment(rows: list[list[str]]) -> bool:
    """머리줄이 bve_alignment.txt 형식인가"""
    if not rows:
        return False
    head = [c.strip().lstrip('\ufeff') for c in rows[0]]
    return head[:3] == list(HEADER[:3])


def parse_alignment(rows: list[list[str]]) -> list[AlignmentRow]:
    out = []
    for i, row in enumerate(rows[1:], start=2):
        if not row or not ''.join(row).strip():
            continue
        try:
            out.append(AlignmentRow(*(float(v) for v in row[:len(HEADER)])))
        except (TypeError, ValueError):
            raise ValueError(f'선형 파일 {i}번째 줄을 읽을 수 없습니다: {",".join(row)}') from None
    return out


def read_alignment(path: str) -> list[AlignmentRow]:
    rows = try_read_file(path)
    if not is_alignment(rows):
        raise ValueError(f'bve_alignment.txt 형식이 아닙니다 (머리줄 {",".join(HEADER)}): {path}')
    return parse_alignment(rows)


def curve_rows(path: str) -> list[list]:
    """곡선 정보 [[측점, 반경, 캔트], ...] — 선형 파일 또는 예전 curve_info.txt"""
    rows = try_read_file(path)
    if is_alignment(rows):
        return [[r.station, r.radius, r.cant] for r in parse_alignment(rows)]
    return rows


def pitch_rows(path: str) -> list[list]:
    """기울기 정보 [[측점, 기울기], ...] — 선형 파일 또는 예전 pitch_info.txt"""
    rows = try_read_file(path)
    if is_alignment(rows):
        return [[r.station, r.pitch] for r in parse_alignment(rows)]
    return rows
