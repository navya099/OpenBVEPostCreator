"""프로젝트: 한 노선(선형)의 입력·설정·표지판 목록(거리표·곡선표·기울기표)

저장 형식은 JSON(.bvepost). 입력 파일(선형·구조물 엑셀)은 내용이 아닌 **경로**만 저장하고,
프로젝트 파일이 있는 폴더 기준 상대경로로 쓴다 (다른 드라이브 등 상대경로가 안 되면 절대경로).
"""
import json
import os
from dataclasses import dataclass, field, fields

from common.stationmanager import REVERSE_CURVE_TYPES, REVERSE_VIP_TYPES
from controller.state import AppState
from model.sign import KINDS, Sign

FORMAT = 'bvepostcreator-project'
VERSION = 1
EXTENSION = '.bvepost'
INPUT_PATHS = ('alignment_path', 'structure_excel_path', 'route_path', 'object_root')

# 종류별 주요점 (표지판 표시 기준)
POINTS = {'거리표': ('km표', 'm표'), '곡선표': ('SP', 'PC', 'CP', 'PS', 'BC', 'EC'), '기울기표': ('BVC', 'VIP', 'EVC')}
STRUCTURES = ('토공', '교량', '터널')
DEFAULT_OFFSET = {'토공': (3.3, 0.0), '교량': (3.0, 0.0), '터널': (4.546, 0.0)}

# 샘플 노선(myopenbveroutes)의 .freeobj 번호 관례: 곡선표 2025~, 기울기표 3025~, 거리표 4025~
DEFAULT_START_INDEX = {'곡선표': 2025, '기울기표': 3025, '거리표': 4025}


@dataclass
class ProjectInputs:
    """입력 파일 (경로는 실행 중에는 절대경로로 들고 있고, 저장할 때만 상대경로로 바꾼다)"""
    alignment_path: str = ''
    structure_excel_path: str = ''
    structure_station_offset: float = 0.0
    route_path: str = ''                   # BVE 노선 파일 (route.csv) — 구조물 단면 (보기, 터널 벽 자동 맞춤)
    object_root: str = ''                  # BVE Object 폴더 (비우면 노선 파일 위쪽 폴더에서 찾는다)
    section_paths: dict = field(default_factory=dict)    # {'토공': 오브젝트 CSV, ...} 노선 파일에서 못 찾을 때


@dataclass
class ProjectSettings:
    alignment_type: str = ''               # 일반철도 | 준고속철도 | 고속철도 | 도시철도
    offset: dict | None = None             # {'토공': (x, y), '교량': (x, y), '터널': (x, y)}
    track_mode: str = 'single'
    track_direction: dict = field(default_factory=lambda: {'main': -1, 'sub': None})
    track_index: dict = field(default_factory=lambda: {'main': 0, 'sub': None})
    track_distance: float = 0.0
    is_reverse: bool = False
    reverse_start: float = 0.0             # 역방향: 설계 끝 지점(reverse_end)의 운영측점
    reverse_end: float | None = None       # 역방향 기준 설계 끝 측점 (None 이면 선형 파일 끝)
    isbrokenchain: bool = False
    brokenchain: float = 0.0
    target_directory: str = ''
    start_index: dict = field(default_factory=lambda: dict(DEFAULT_START_INDEX))
    bridge_fit: bool = True                # 교량 표지판을 구조물 단면의 난간 턱에 맞춤 (단면을 지정했을 때만)
    pole_fit: bool = True                  # 토공 표지판 기둥을 구조물 단면의 바닥까지 늘임 (단면을 지정했을 때만)
    rail_fit: bool = True                  # 대피선 등 옆 선로에 너무 가까운 토공 표지판의 x 를 옮김 (노선 파일이 있을 때만)
    tunnel_fit: bool = True                # 터널 표지판 x 를 구조물 단면의 벽에 맞춤 (단면을 지정했을 때만)


@dataclass
class Project:
    inputs: ProjectInputs = field(default_factory=ProjectInputs)
    settings: ProjectSettings = field(default_factory=ProjectSettings)
    signs: list[Sign] = field(default_factory=list)
    path: str = ''                         # 저장된 파일 경로 (저장 안 했으면 빈 값)

    # ── 표지판 목록 ──────────────────────────────────────────────
    def signs_of(self, kind: str) -> list[Sign]:
        """해당 종류 표지판 (측점 순, 같은 측점은 목록 순서 유지)"""
        return sorted((s for s in self.signs if s.kind == kind), key=lambda s: s.station)

    def find(self, sign_id: str) -> Sign | None:
        return next((s for s in self.signs if s.id == sign_id), None)

    def user_signs_in(self, kind: str, start: float, end: float) -> list[Sign]:
        """[start, end) 안의 수정·수동 표지판 — 다시 생성할 때 사용자에게 물어볼 대상"""
        return [s for s in self.signs if s.kind == kind and s.source != 'auto' and start <= s.station < end]

    def replace_range(self, kind: str, start: float, end: float, new_signs: list[Sign], keep_user: bool = True):
        """[start, end) 의 해당 종류 표지판을 새로 생성한 목록으로 바꾼다.

        keep_user=True: 수정·수동 표지판은 남기고, 그 표지판이 처음 만들어진 자리(Sign.key = 측점:주요점)의
            새 자동 표지판은 버린다 (수정본 우선 — 편집으로 측점·주요점이 바뀌어도 원래 자리를 대신한다).
        keep_user=False: 범위 안은 모두 새 목록으로 바꾼다.
        """
        def in_range(s):
            return s.kind == kind and start <= s.station < end

        kept = [s for s in self.signs if in_range(s) and keep_user and s.source != 'auto']
        taken = {s.key for s in kept}
        added = [s for s in new_signs if s.key not in taken and start <= s.station < end]
        self.signs = [s for s in self.signs if not in_range(s)] + kept + added

    def design_point_of(self, kind: str, point: str) -> str:
        """표지판 주요점 → 템플릿을 고르는 설계 주요점 (역방향이면 시·종점이 뒤바뀐다)"""
        if not self.settings.is_reverse:
            return point
        table = REVERSE_CURVE_TYPES if kind == '곡선표' else REVERSE_VIP_TYPES if kind == '기울기표' else {}
        return table.get(point, point)

    def update_sign(self, sign_id: str, **changes) -> Sign:
        """표지판 속성 변경. 자동 표지판을 바꾸면 '수정'(edited)으로 표시한다.

        - point 만 바꾸면 design_point 도 맞춘다 (템플릿).
        - station 만 바꾸면 label_station 도 같은 거리만큼 옮긴다 (역방향은 반대 방향).
        """
        sign = self.find(sign_id)
        if sign is None:
            raise KeyError(sign_id)
        for key in changes:
            if key in ('id', 'source', 'kind') or not hasattr(sign, key):
                raise AttributeError(f'바꿀 수 없는 속성: {key}')
        if 'point' in changes:
            if changes['point'] not in POINTS[sign.kind]:
                raise ValueError(f"{sign.kind} 주요점이 아닙니다: {changes['point']}")
            changes.setdefault('design_point', self.design_point_of(sign.kind, changes['point']))
        if 'structure' in changes and changes['structure'] not in STRUCTURES:
            raise ValueError(f"구조물이 아닙니다: {changes['structure']}")
        if 'station' in changes and 'label_station' not in changes:
            delta = changes['station'] - sign.station
            changes['label_station'] = sign.label_station + (-delta if self.settings.is_reverse else delta)
        for key, value in changes.items():
            setattr(sign, key, value)
        if changes and sign.source == 'auto':
            sign.source = 'edited'
        return sign

    def add_sign(self, sign: Sign) -> Sign:
        """임의 위치 표지판 추가 (수동)"""
        sign.source = 'manual'
        self.signs.append(sign)
        return sign

    def remove_sign(self, sign_id: str):
        self.signs = [s for s in self.signs if s.id != sign_id]

    # ── 생성기와 연결 ────────────────────────────────────────────
    def state_for(self, kind: str, start: float = 0.0, end: float = 0.0, reverse_end: float | None = None) -> AppState:
        """제너레이터에 넘길 실행 상태. reverse_end: 역방향 기준 설계 끝 측점 (설정값이 있으면 그것)"""
        if self.settings.reverse_end is not None:
            reverse_end = self.settings.reverse_end
        if kind not in KINDS:
            raise ValueError(f'알 수 없는 제표 종류: {kind}')
        st, inp = self.settings, self.inputs
        return AppState(
            start_station=start, end_station=end, reverse_start=st.reverse_start, reverse_end=reverse_end, is_reverse=st.is_reverse,
            brokenchain=st.brokenchain, isbrokenchain=st.isbrokenchain, alignment_type=st.alignment_type,
            structure_excel_path=inp.structure_excel_path, offset=st.offset,
            target_directory=st.target_directory, posttype=kind, track_distance=st.track_distance,
            start_index=st.start_index.get(kind, DEFAULT_START_INDEX[kind]), track_mode=st.track_mode,
            track_direction=st.track_direction, track_index=st.track_index,
            alignment_path=inp.alignment_path, structure_station_offset=inp.structure_station_offset,
        )

    # ── 저장 / 불러오기 ──────────────────────────────────────────
    def to_dict(self, base_dir: str = '') -> dict:
        inputs = {f.name: getattr(self.inputs, f.name) for f in fields(self.inputs)}
        settings = {f.name: getattr(self.settings, f.name) for f in fields(self.settings)}
        for key in INPUT_PATHS:
            inputs[key] = _relative(inputs[key], base_dir)
        inputs['section_paths'] = {k: _relative(v, base_dir) for k, v in self.inputs.section_paths.items() if v}
        settings['target_directory'] = _relative(settings['target_directory'], base_dir)
        if settings['offset']:
            settings['offset'] = {k: list(v) for k, v in settings['offset'].items()}
        return {'format': FORMAT, 'version': VERSION, 'inputs': inputs, 'settings': settings,
                'signs': [s.to_dict() for s in self.signs]}

    @classmethod
    def from_dict(cls, data: dict, base_dir: str = '') -> 'Project':
        if data.get('format') != FORMAT:
            raise ValueError('프로젝트 파일이 아닙니다.')
        if data.get('version', 0) > VERSION:
            raise ValueError(f"더 새 버전의 프로젝트 파일입니다 (버전 {data['version']}).")
        inputs = ProjectInputs(**_known(ProjectInputs, data.get('inputs', {})))
        settings = ProjectSettings(**_known(ProjectSettings, data.get('settings', {})))
        for key in INPUT_PATHS:
            setattr(inputs, key, _absolute(getattr(inputs, key), base_dir))
        inputs.section_paths = {k: _absolute(v, base_dir) for k, v in (inputs.section_paths or {}).items()}
        settings.target_directory = _absolute(settings.target_directory, base_dir)
        if settings.offset:
            settings.offset = {k: tuple(v) for k, v in settings.offset.items()}
        settings.start_index = {**DEFAULT_START_INDEX, **(settings.start_index or {})}
        return cls(inputs=inputs, settings=settings, signs=[Sign.from_dict(s) for s in data.get('signs', [])])

    def save(self, path: str = ''):
        path = path or self.path
        if not path:
            raise ValueError('저장할 경로가 없습니다.')
        if not path.lower().endswith(EXTENSION):
            path += EXTENSION
        data = self.to_dict(os.path.dirname(os.path.abspath(path)))
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)      # 쓰다가 실패해도 기존 파일은 남는다
        self.path = path
        return path

    @classmethod
    def load(cls, path: str) -> 'Project':
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        project = cls.from_dict(data, os.path.dirname(os.path.abspath(path)))
        project.path = path
        return project


def _known(cls, data: dict) -> dict:
    """모르는 키(새 버전에서 추가된 항목 등)는 무시"""
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names}


def _relative(path: str, base_dir: str) -> str:
    if not path or not base_dir:
        return path
    try:
        return os.path.relpath(path, base_dir).replace(os.sep, '/')
    except ValueError:       # Windows: 다른 드라이브
        return path


def _absolute(path: str, base_dir: str) -> str:
    if not path or not base_dir or os.path.isabs(path) or (len(path) > 1 and path[1] == ':'):
        return path
    return os.path.normpath(os.path.join(base_dir, path))
