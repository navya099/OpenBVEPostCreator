"""표지판 한 개 — 생성(계산)과 내보내기(이미지·CSV·구문) 사이의 공통 데이터

제너레이터의 build() 는 Sign 목록을 만들고(부수효과 없음), output_files() 가 그 목록으로
이미지·오브젝트 CSV·.freeobj 구문을 만든다. UI(테이블·뷰포트)와 프로젝트 저장도 이 목록을 다룬다.
"""
import dataclasses
import uuid
from dataclasses import dataclass, field
from enum import Enum

KINDS = ('거리표', '곡선표', '기울기표')
SOURCES = ('auto', 'edited', 'manual')   # 자동 생성 / 자동 생성 후 수정 / 사용자가 추가

DERIVED = {'derived': True}              # 저장하지 않는 필드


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
        x, y: 선로 기준 설치 위치. None 이면 자동 — x 는 fit(터널 벽·교량 턱 맞춤), 없으면 구조물별 기본 오프셋
        params: 종류별 값 (곡선표: ip, speed / 기울기표: vip, prev_slope, next_slope, distance)
        source: auto | edited | manual
        key: 처음 만들어진 자리 '측점:주요점' — 편집해도 바뀌지 않는다. 다시 생성할 때 수정본이 어느 자동 표지판을
            대신하는지 찾는 데 쓴다.
        fit, pole: 구조물 단면에 자동으로 맞춘 결과 (project.fitting) — 단면에서 다시 구하므로 저장하지 않는다
            fit = 터널 벽·교량 난간 턱에 맞춘 선로별 x, pole = 토공 바닥·교량 턱까지 기둥을 늘인 길이 (판 높이는 그대로)
        fit_note, fit_failed: 맞춤 설명, 맞추지 못했는지
        fit_far: 확폭 구간의 바깥벽에 붙어 자기 선로에서 먼지 (확인하라고 ⚠ 로 보인다)
        platform: 승강장 위에 서면 그 바닥 높이 (y)
        rail_note, rail_failed: 옆 선로(대피선 등)를 피해 옮긴 설명, 옆 선로에 너무 가까운 채로 남았는지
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
    key: str = ''
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    fit: dict = field(default_factory=dict, compare=False, metadata=DERIVED)      # {'main': x, 'sub': x}
    pole: float = field(default=0.0, compare=False, metadata=DERIVED)
    fit_note: str = field(default='', compare=False, metadata=DERIVED)
    fit_failed: bool = field(default=False, compare=False, metadata=DERIVED)
    fit_far: bool = field(default=False, compare=False, metadata=DERIVED)
    platform: float | None = field(default=None, compare=False, metadata=DERIVED)
    rail_note: str = field(default='', compare=False, metadata=DERIVED)
    rail_failed: bool = field(default=False, compare=False, metadata=DERIVED)

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f'알 수 없는 제표 종류: {self.kind}')
        if self.source not in SOURCES:
            raise ValueError(f'알 수 없는 출처: {self.source}')
        if not self.design_point:
            self.design_point = self.point
        if not self.key:
            self.key = f'{float(self.station):g}:{self.point}'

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

    def offset(self, defaults: dict, track: str = 'main') -> tuple[float, float]:
        """(x, y) — 비어 있는 값은 단면에 맞춘 값, 없으면 구조물별 기본 오프셋으로 채운다.
        track: 복선은 선로마다 벽까지 거리가 다를 수 있다 (main | sub)"""
        dx, dy = defaults[self.structure]
        dx = self.fit.get(track, dx)
        return (dx if self.x is None else self.x, dy if self.y is None else self.y)

    def to_dict(self) -> dict:
        """JSON 으로 쓸 수 있는 dict (params 안의 IPdata·VIPdata 등은 형식 이름을 붙여 보관)"""
        data = {f.name: getattr(self, f.name) for f in dataclasses.fields(self)
                if not f.metadata.get('derived')}
        data['params'] = {k: _encode(v) for k, v in self.params.items()}
        return data

    @classmethod
    def from_dict(cls, data: dict) -> 'Sign':
        data = dict(data)
        data['params'] = {k: _decode(v) for k, v in data.get('params', {}).items()}
        return cls(**data)


def _types() -> dict:
    """params 에 들어갈 수 있는 데이터 형식 (이름 → 클래스)"""
    from curvepost.curve_util import CurveDirection
    from model.curve.ipdata import IPdata
    from model.grade.vipdata import VIPdata
    return {c.__name__: c for c in (IPdata, VIPdata, CurveDirection)}


def _encode(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        if type(value).__name__ not in _types():
            raise TypeError(f'저장할 수 없는 형식: {type(value).__name__}')
        return {'__type__': type(value).__name__,
                **{f.name: _encode(getattr(value, f.name)) for f in dataclasses.fields(value)}}
    if isinstance(value, Enum):
        return {'__type__': type(value).__name__, 'value': value.value}
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    if isinstance(value, dict):
        return {k: _encode(v) for k, v in value.items()}
    return value


def _decode(value):
    if isinstance(value, dict):
        if '__type__' in value:
            cls = _types()[value['__type__']]
            if issubclass(cls, Enum):
                return cls(value['value'])
            return cls(**{k: _decode(v) for k, v in value.items() if k != '__type__'})
        return {k: _decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value
