import os
from dataclasses import dataclass, field

from common.bve_syntax import freeobj_line, rotation_for, validate_track_mode
from infrastructure.csvmanager import CSVManager
from infrastructure.filemanager import FileSystemService


@dataclass
class CopyResult:
    """결과 복사 결과

    Attributes:
        copied: 복사한 파일 수
        overwritten: 그중 대상 폴더의 기존 파일을 덮어쓴 수
        missing: CSV가 참조하지만 작업 폴더에 없는 텍스처 (BVE에서 텍스처 누락으로 보임)
    """
    copied: int
    overwritten: int
    missing: list[str] = field(default_factory=list)


class BaseOutputManager:
    """결과물(구문 텍스트, 인덱스 파일) 생성 및 대상 폴더 복사 공통 기능"""

    def __init__(self, work_directory, target_directory, offset, mode, direction, index):
        self.work_directory = work_directory
        self.target_directory = target_directory
        self.offset = offset
        self.track_mode = mode
        self.track_direction = direction
        self.track_index = index

    RESULT_EXTENSIONS = ('.csv', '.txt')  # 오브젝트 CSV, BVE 구문 텍스트

    def copy_result_files(self) -> 'CopyResult':
        """작업 폴더의 결과물을 대상 폴더로 복사한 뒤 작업 폴더를 정리한다.

        복사 대상은 오브젝트 CSV·구문 텍스트와, 그 CSV들이 LoadTexture로 실제 참조하는 텍스처뿐이다.
        (중간 작업 파일, 쓰이지 않는 템플릿 이미지는 복사하지 않는다)
        대상 폴더의 기존 파일은 지우지 않고, 같은 이름의 파일만 덮어쓴다.
        """
        self._check_target_directory()
        results = sorted(f for f in os.listdir(self.work_directory)
                         if f.lower().endswith(self.RESULT_EXTENSIONS)
                         and os.path.isfile(os.path.join(self.work_directory, f)))
        textures = set()
        for f in results:
            if f.lower().endswith('.csv'):
                textures |= CSVManager.referenced_textures(os.path.join(self.work_directory, f))

        copied, overwritten, missing = FileSystemService.copy_named_files(
            self.work_directory, self.target_directory, results + sorted(textures))
        FileSystemService.remove_directory(self.work_directory)
        return CopyResult(copied, overwritten, missing)

    def _check_target_directory(self):
        """대상 폴더가 작업 폴더와 같거나 그 안에 있으면, 작업 폴더 정리 시 결과물이 함께 지워지므로 거부"""
        if not self.target_directory:
            raise ValueError("대상 디렉터리가 지정되지 않았습니다.")
        work = os.path.realpath(self.work_directory)
        target = os.path.realpath(self.target_directory)
        if target == work or target.startswith(work + os.sep):
            raise ValueError(f"대상 디렉터리는 작업 폴더({self.work_directory}) 밖에 있어야 합니다.")

    def create_post_lines(self, data_list, prefix: str, type_attr: str) -> list[str]:
        """오브젝트 데이터 목록을 .freeobj 구문 목록으로 변환

        Args:
            data_list: no, structure, station, object_index, offset 속성을 가진 객체 목록
            prefix: 주석 접두어 (예: 'IP', 'VIP')
            type_attr: 주석에 넣을 종류 속성명 (예: 'curvetype', 'vcurve_type')
        """
        validate_track_mode(self.track_mode)
        texts = []
        for data in data_list:
            kind = getattr(data, type_attr)
            if self.track_mode == 'single':
                texts.append(self._line(data, 'main', f"{prefix}{data.no}_{kind}-{data.structure}"))
            else:
                texts.append(self._line(data, 'main', f"{prefix}{data.no}하_{kind}-{data.structure}"))
                texts.append(self._line(data, 'sub', f"{prefix}{data.no}상_{kind}-{data.structure}"))
        return texts

    def _line(self, data, track: str, comment: str) -> str:
        direction = self.track_direction[track]
        offset = data.offset
        if track == 'sub' and getattr(data, 'sub_offset', None) is not None:
            offset = data.sub_offset
        x = direction * offset[0]
        return freeobj_line(data.station, self.track_index[track], data.object_index,
                            x, offset[1], rotation_for(direction), comment)

    @staticmethod
    def write_index_txt(data_list, output_file):
        """.freeobj(idx) 경로 정의 파일 저장"""
        FileSystemService.create_txt(
            output_file,
            [f".freeobj({d.object_index}) {d.object_path}/{d.filename}.csv\n" for d in data_list]
        )
