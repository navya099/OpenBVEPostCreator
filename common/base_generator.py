import os

from common.stationmanager import StationMapper
from config import GeneratorPaths
from infrastructure.filemanager import FileSystemService
from infrastructure.structuresystem import StructureProcessor


class BaseObjectGenerator:
    """선로제표 제너레이터 공통 뼈대 (Template Method)

    하위 클래스는 ``NAME``, ``PATHS`` 를 지정하고 ``build`` / ``output_files`` 만 구현한다.
    """
    NAME: str = ''
    PATHS: GeneratorPaths | None = None

    def __init__(self, state, logger, paths: GeneratorPaths | None = None):
        self.state = state
        self.log = logger
        paths = paths or self.PATHS
        self.base_source_directory = paths.source_root if paths else ''
        self.work_directory = paths.work_directory if paths else ''
        self.source_directory = ''
        self.structure_processor = None
        self.start_sta = 0.0
        self.end_sta = 0.0

    @property
    def brokenchain(self) -> float:
        """적용할 파정 값. 역방향은 '역방향 시작 측점'이 운영측점을 정하므로 파정을 쓰지 않는다."""
        return 0.0 if self.state.is_reverse else self.state.effective_brokenchain

    @property
    def reverse_end(self) -> float:
        """역방향 기준 설계 끝 측점 — 구간만 생성할 때도 노선 끝 기준으로 표지 측점을 맞춘다"""
        return self.end_sta if self.state.reverse_end is None else self.state.reverse_end

    def station_mapper(self) -> StationMapper:
        """설계측점 → 표지판(운영) 측점·주요점 변환기"""
        return StationMapper(brokenchain=self.brokenchain, is_reverse=self.state.is_reverse,
                             forward_end=self.reverse_end, reverse_start=self.state.reverse_start)

    # ── 템플릿 메서드 ─────────────────────────────────────────────
    def generate(self):
        try:
            self.log(f"{self.NAME} 생성 시작")
            self.export(self.plan())
            self.log("모든 작업이 완료됐습니다.")
        except Exception as e:
            self.log(f"[오류] {e}")

    def plan(self):
        """준비(작업 폴더·측점 범위·구조물) 후 설치할 표지판 목록(Sign)을 만든다. 결과 파일은 만들지 않는다."""
        self.prepare_directories()
        self.start_sta, self.end_sta = self.calculate_stations()
        self.load_structure_processor()
        return self.build()

    def export(self, signs):
        """표지판 목록 → 이미지·오브젝트 CSV·구문 파일을 만들어 대상 폴더로 복사.

        plan() 없이(예: 저장된 프로젝트의 표지판 목록) 불러도 된다. 작업 폴더는 매번 새로 준비한다.
        """
        self.prepare_directories()
        self.output_files(signs)

    def build(self):
        """표지판 목록(list[Sign]) 생성 — 하위 클래스 구현"""
        raise NotImplementedError

    def output_files(self, signs):
        """표지판 목록으로 결과 파일 생성·복사 — 하위 클래스 구현"""
        raise NotImplementedError

    # ── 공통 단계 ─────────────────────────────────────────────────
    def calculate_stations(self):
        """작업 범위 (설계측점).

        오브젝트 위치는 노선 파일과 같은 설계측점으로 쓰고, 파정(운영측점)은
        표지판 글자에만 반영한다. BVE 안에서의 측점 맞춤은 route.csv의
        ``$Include(파일:오프셋)`` 이 담당한다.
        """
        return self.state.start_station, self.state.end_station

    def prepare_directories(self):
        self.source_directory = os.path.join(self.base_source_directory, self.state.alignment_type)
        self.log(f"소스 경로: {self.source_directory}")

        # 작업 폴더는 프로그램 전용 임시 폴더이므로 매번 비우고 시작한다
        FileSystemService.reset_directory(self.work_directory)
        FileSystemService.copy_files(
            self.source_directory,
            self.work_directory,
            include_extensions=['.jpg', '.png'],
            exclude_extensions=['.dxf', '.ai', '.csv'],
        )
        self.log(f"작업 디렉토리: {self.work_directory}")
        self.log(f"대상 디렉토리: {self.state.target_directory}")

    def copy_results(self, output_manager):
        """결과물(CSV·TXT와 CSV가 참조하는 텍스처)을 대상 폴더로 복사 (기존 파일은 유지, 같은 이름만 덮어씀)"""
        self.log("파일 복사 중...")
        result = output_manager.copy_result_files()
        self.log(f"파일 {result.copied}개 복사 완료 (기존 파일 덮어씀: {result.overwritten}개)")
        if result.missing:
            self.log(f"⚠️ CSV가 참조하지만 없는 텍스처 {len(result.missing)}개: {', '.join(result.missing)}")

    def load_structures(self):
        processor = StructureProcessor(self.state.structure_excel_path,
                                        station_offset=self.state.structure_station_offset)
        processor.process_structure(self.brokenchain)
        return processor

    def load_structure_processor(self):
        self.log("구조물 정보 불러오는 중...")
        self.structure_processor = self.load_structures()
        self.log("구조물 정보가 성공적으로 로드되었습니다.")

    def create_output_manager(self, manager_cls):
        return manager_cls(
            self.work_directory,
            self.state.target_directory,
            self.state.offset,
            self.state.track_mode,
            self.state.track_direction,
            self.state.track_index
        )
