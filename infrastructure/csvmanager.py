import os

from infrastructure import assembly

class CSVManager:
    """CSV처리용 모듈"""
    @staticmethod
    def copy_and_export_csv(
        open_filename: str,
        output_filename: str,
        source_directory: str,
        work_directory: str,
        replacements: dict,
        append_files: tuple[str, ...] = (),
    ):
        """원본 CSV(와 덧붙일 CSV들)를 합쳐 문자열을 교체한 사본을 작업 폴더에 저장

        Arguments:
            open_filename: 원본 파일명 (확장자 제외)
            output_filename: 사본 파일명 (확장자 제외)
            source_directory: 소스폴더
            work_directory: 작업 폴더
            replacements: 교체할 문자열 딕셔너리
            append_files: 원본 뒤에 이어 붙일 CSV 파일 경로들 (교체는 붙인 내용에도 적용됨)
        Returns:
            사본 파일 경로
        """
        output_file = os.path.join(work_directory, f'{output_filename}.csv')

        lines = CSVManager.template_lines(source_directory, open_filename)
        for add_file in append_files:
            if lines and not lines[-1].endswith('\n'):
                lines[-1] += '\n'
            lines += CSVManager._read_lines(add_file)

        new_lines = []
        for line in lines:
            for old, new in replacements.items():
                line = line.replace(old, new)
            new_lines.append(line)

        with open(output_file, 'w', encoding='utf-8') as f:
            f.writelines(new_lines)

        return output_file

    @staticmethod
    def template_lines(source_directory: str, template_name: str) -> list[str]:
        """템플릿 CSV 내용. 통짜 CSV가 없으면 부품 조립 정보(assembly.json)로 만든다."""
        path = os.path.join(source_directory, f'{template_name}.csv')
        if os.path.exists(path):
            return CSVManager._read_lines(path)
        return assembly.assemble_lines(source_directory, template_name)

    @staticmethod
    def template_placement(source_directory: str, template_name: str) -> tuple[float, float] | None:
        """조립 템플릿이면 설치점에서 얻은 .freeobj (옆 거리, y). 통짜 CSV 템플릿이면 None (구조물별 offset 사용)."""
        if os.path.exists(os.path.join(source_directory, f'{template_name}.csv')):
            return None
        return assembly.freeobj_placement(source_directory, template_name)

    @staticmethod
    def _read_lines(path):
        with open(path, 'r', encoding='utf-8') as f:
            return f.readlines()

    @staticmethod
    def referenced_textures(csv_path: str) -> set[str]:
        """BVE 오브젝트 CSV의 LoadTexture 구문이 참조하는 텍스처 파일명 (주간/야간 모두)"""
        textures = set()
        for line in CSVManager._read_lines(csv_path):
            parts = [p.strip() for p in line.split(';')[0].split(',')]
            if parts and parts[0].lower() == 'loadtexture':
                textures.update(p for p in parts[1:3] if p)
        return textures
