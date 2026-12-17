"""표지판 한 개 — 생성(계산)과 내보내기(이미지·CSV·구문) 사이의 공통 데이터

제너레이터의 build() 는 Sign 목록을 만들고(부수효과 없음), output_files() 가 그 목록으로
이미지·오브젝트 CSV·.freeobj 구문을 만든다. UI(테이블·뷰포트)와 프로젝트 저장도 이 목록을 다룬다.
"""
import uuid
from dataclasses import asdict, dataclass, field

KINDS = ('거리표', '곡선표', '기울기표')
SOURCES = ('auto', 'edited', 'manual')   # 자동 생성 / 자동 생성 후 수정 / 사용자가 추가


@dataclass
class Sign:
    """
    Attributes:
        kind: 제표 종류 (거리표 | 곡선표 | 기울기표)
        station: 설치 위치 (설계측점, 노선 파일과 같은 측점)
        label_station: 표지판에 적히는 측점 (운영측점: 파정·역방향 반영)
        point: 표지판에 표시할 주요점 (km표/m표, SP/PC/CP/PS/BC/EC, BVC/VIP/EVC) — 운영 방향 기준
        design_point: 템플릿을 고르는 설계 방향 주요점 (정방향이면 point 와 같다)
        no: IP/VIP 번호 (거리표는 0)
        structure: 토공 | 교량 | 터널
        x, y: 선로 기준 설치 위치. None 이면 구조물별 기본 오프셋을 쓴다
        params: 종류별 값 (곡선표: ip, speed / 기울기표: vip, prev_slope, next_slope, distance)
        source: auto | edited | manual
    """
    kind: str
    station: float
    label_station: float
    point: str
    design_point: str = ''
    no: int = 0
    structure: str = '토공'
    x: float | None = None
    y: float | None = None
    params: dict = field(default_factory=dict)
    source: str = 'auto'
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f'알 수 없는 제표 종류: {self.kind}')
        if self.source not in SOURCES:
            raise ValueError(f'알 수 없는 출처: {self.source}')
        if not self.design_point:
            self.design_point = self.point

    @property
    def template(self) -> str:
        """오브젝트 템플릿 CSV 이름 (확장자 없음)"""
        return f'{self.design_point}_{self.structure}용'

    @property
    def name(self) -> str:
        """결과 오브젝트·텍스처 이름 (확장자 없음)"""
        if self.kind == '거리표':
            return str(self.label_station)
        prefix = 'IP' if self.kind == '곡선표' else 'VIP'
        return f'{prefix}{self.no}_{self.point}'

    def offset(self, defaults: dict) -> tuple[float, float]:
        """(x, y) — 비어 있는 값은 구조물별 기본 오프셋으로 채운다"""
        dx, dy = defaults[self.structure]
        return (dx if self.x is None else self.x, dy if self.y is None else self.y)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> 'Sign':
        return cls(**data)
