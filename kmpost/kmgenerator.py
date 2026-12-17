from common.base_generator import BaseObjectGenerator
from config import KM_PATHS
from kmpost.kmbuilder import KMObjectBuilder
from kmpost.km_output_manager import KMOutputManager
from model.sign import Sign


class KMGenerator(BaseObjectGenerator):
    """거리표 제너레이터"""
    NAME = '거리표'
    PATHS = KM_PATHS

    def build(self):
        interval = 100 if self.state.alignment_type == '도시철도' else 200
        if self.state.is_reverse and self.brokenchain:
            self.log("역방향에서는 '역방향 시작 측점'이 운영측점을 정하므로 파정 값은 무시합니다.")
        self.log("KM Object 생성 중...")
        builder = KMObjectBuilder(
            self.start_sta,
            self.end_sta,
            structure_processor=self.structure_processor,
            alignmenttype=self.state.alignment_type,
            offset=self.state.offset,
            interval=interval,
            reverse_start=self.state.reverse_start,
            is_reverse=self.state.is_reverse,
            brokenchain=self.brokenchain,
            reverse_end=self.reverse_end,
        )
        return [Sign('거리표', station=stadata.origin_sta, label_station=stadata.after_sta,
                     point=post_type, structure=structure)
                for stadata, post_type, structure in builder.run()]

    def output_files(self, signs: list[Sign]):
        output_manager = self.create_output_manager(KMOutputManager)
        index_datas, post_datas = output_manager.generate_images_csv_bve(
            signs, self.source_directory, self.state.alignment_type, self.state.start_index
        )
        self.log("파일 저장 중...")
        output_manager.save_txt_files(index_datas, post_datas)
        self.copy_results(output_manager)
