from infrastructure.csvmanager import CSVManager


class CurveOutputService:
    @staticmethod
    def copy_and_export(source_directory, work_directory, openfile_name, img_f_name, template_type, radius,
                        append_files=(), pole=0.0):
        """template_type: 템플릿 CSV의 자리표시 텍스처 이름 ({template_type}.png) — 템플릿을 고른 주요점"""
        return CSVManager.copy_and_export_csv(
            openfile_name,
            img_f_name,
            source_directory,
            work_directory,
            replacements={
                f"LoadTexture, {template_type}.png,": f"LoadTexture, {img_f_name}.png,",
                "LoadTexture, R.png,": f"LoadTexture, {img_f_name}_{int(radius)}.png,"
            },
            append_files=append_files,
            pole=pole)
