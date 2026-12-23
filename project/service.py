"""프로젝트 단위 생성·내보내기

UI 는 이 서비스로:
  1. plan(kind, 구간)       — 새 표지판 목록 계산 (프로젝트는 그대로)
  2. project.user_signs_in() 으로 수정·수동 표지판이 있으면 사용자에게 보존/덮어쓰기를 묻고
  3. project.replace_range(...) 로 반영
  4. fit()                  — 터널 표지판 x 를 단면의 벽에 맞춤 (export 도 내보내기 전에 한다)
  5. export()               — 프로젝트의 표지판 목록으로 결과 파일 생성
"""
from common.alignment import curve_rows
from common.generator_factory import GeneratorFactory
from common.info_format import InfoFormat, detect_info_format
from config import CURVE_PATHS, GRADE_PATHS, KM_PATHS
from model.sign import KINDS
from project.fitting import fit_signs
from project.project import Project
from project.structures import StructureSections

DEFAULT_PATHS = {'거리표': KM_PATHS, '곡선표': CURVE_PATHS, '기울기표': GRADE_PATHS}
BLOCK = 25.0     # 선형 파일 한 줄 간격


class ProjectService:
    def __init__(self, project: Project, log=print, paths: dict | None = None):
        self.project = project
        self.log = log
        self.paths = {**DEFAULT_PATHS, **(paths or {})}

    def _generator(self, kind, start=0.0, end=0.0):
        reverse_end = None
        if self.project.settings.is_reverse and self.project.settings.reverse_end is None:
            reverse_end = self.full_range()[1] - BLOCK     # 선형 파일 마지막 측점
        state = self.project.state_for(kind, start, end, reverse_end)
        return GeneratorFactory.GENERATORS[kind](state, self.log, self.paths[kind])

    def sign_factory(self):
        """임의 위치 표지판(수동)을 만드는 팩토리 — 노선 데이터를 한 번 읽어 둔다"""
        from project.manual import SignFactory
        return SignFactory(self.project, self._generator)

    def full_range(self) -> tuple[float, float]:
        """선형 파일 전체 범위 [첫 측점, 마지막 측점 + 한 블록)"""
        path = self.project.inputs.alignment_path
        if not path:
            raise ValueError('선형 파일이 지정되지 않았습니다.')
        if detect_info_format(path) != InfoFormat.BVE:
            raise ValueError('이 선형 형식은 전체 범위를 알 수 없습니다. 구간을 입력하세요.')
        stations = [float(r[0]) for r in curve_rows(path)]
        if not stations:
            raise ValueError('선형 파일이 비어 있습니다.')
        return min(stations), max(stations) + BLOCK

    def check_inputs(self, kind: str):
        missing = []
        if not self.project.settings.alignment_type:
            missing.append('노선 종류')
        if not self.project.inputs.structure_excel_path:
            missing.append('구조물 엑셀 파일')
        if not self.project.settings.offset:
            missing.append('오프셋')
        if kind != '거리표' and not self.project.inputs.alignment_path:
            missing.append('선형 파일')
        if missing:
            raise ValueError(f"다음 설정이 필요합니다: {', '.join(missing)}")

    def plan(self, kind: str, start: float | None = None, end: float | None = None):
        """[start, end) 구간(없으면 전체)의 새 표지판 목록. 프로젝트는 바꾸지 않는다.

        Returns: (start, end, signs)
        """
        self.check_inputs(kind)
        if start is None or end is None:
            full = self.full_range()
            start = full[0] if start is None else start
            end = full[1] if end is None else end
        if end <= start:
            raise ValueError('끝 측점은 시작 측점보다 커야 합니다.')
        self.log(f'{kind} 계산 중... ({start} ~ {end})')
        signs = self._generator(kind, start, end).plan()
        self.log(f'{kind} {len(signs)}개')
        return start, end, signs

    def generate(self, kind: str, start: float | None = None, end: float | None = None, keep_user: bool = True):
        """계산 + 프로젝트 반영 (UI 가 묻지 않는 경우용)"""
        start, end, signs = self.plan(kind, start, end)
        self.project.replace_range(kind, start, end, signs, keep_user=keep_user)
        return signs

    def fit(self):
        """터널 표지판 x 를 구조물 단면의 벽에 맞춘다 (단면을 지정하지 않았으면 기본 오프셋 그대로)"""
        return fit_signs(self.project, StructureSections.from_project(self.project))

    def index_ranges(self) -> dict:
        """종류별 .freeobj 번호 범위 [시작, 끝)"""
        st = self.project.settings.start_index
        return {k: (st[k], st[k] + len(self.project.signs_of(k))) for k in KINDS if self.project.signs_of(k)}

    def check_export(self):
        if not self.project.settings.target_directory:
            raise ValueError('대상 디렉터리가 지정되지 않았습니다.')
        ranges = sorted(self.index_ranges().items(), key=lambda kv: kv[1])
        for (k1, (s1, e1)), (k2, (s2, e2)) in zip(ranges, ranges[1:]):
            if s2 < e1:
                raise ValueError(f'.freeobj 번호가 겹칩니다: {k1} {s1}~{e1 - 1}, {k2} {s2}~{e2 - 1}')

    def export(self, kinds=KINDS):
        """표지판이 있는 종류만 결과 파일 생성 (없는 종류의 기존 결과는 건드리지 않는다)"""
        self.check_export()
        result = self.fit()
        if result.fitted or result.failed:
            self.log(str(result))
        done = []
        for kind in kinds:
            signs = self.project.signs_of(kind)
            if not signs:
                continue
            self.log(f'{kind} 내보내는 중... ({len(signs)}개)')
            self._generator(kind).export(signs)
            done.append(kind)
        self.log('내보내기 완료' if done else '내보낼 표지판이 없습니다.')
        return done
