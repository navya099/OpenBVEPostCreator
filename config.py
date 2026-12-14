"""프로그램 전역 설정값.

하드코딩되어 각 제너레이터에 흩어져 있던 작업 경로를 한 곳에 모은다.
경로를 바꾸려면 이 파일만 수정하면 된다.
"""
import os
import tempfile
from dataclasses import dataclass


@dataclass(frozen=True)
class GeneratorPaths:
    """제너레이터별 작업 경로

    Attributes:
        source_root: 노선 종류별 소스 폴더들의 상위 폴더 (예: <source_root>/일반철도)
        work_directory: 중간 결과물을 만드는 작업 폴더
    """
    source_root: str
    work_directory: str


# 소스 에셋: 저장소의 assets/<종류>/<노선종류>/
ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets')
# 작업 폴더: OS 임시 폴더 아래 (실행할 때마다 비워지고, 결과 복사 후 삭제됨)
WORK_ROOT = os.path.join(tempfile.gettempdir(), 'bvepostcreator')


def _paths(kind: str) -> GeneratorPaths:
    return GeneratorPaths(os.path.join(ASSETS_DIR, kind), os.path.join(WORK_ROOT, kind))


KM_PATHS = _paths('km_post')
CURVE_PATHS = _paths('curve')
GRADE_PATHS = _paths('pitch')

# 선택 가능한 옵션
ALIGNMENT_TYPES = ['도시철도', '일반철도', '준고속철도', '고속철도']
POST_TYPES = ['거리표', '곡선표', '기울기표', '구조물표']
