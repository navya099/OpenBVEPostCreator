from curvepost.curveline.output_service import CurveOutputService
from curvepost.curve_util import format_cant
from curvepost.spiral_processor import SpiralProcessor
from curvepost.train.output_manager import TrainOutputManager
from curvepost.train.post_data import TrainPostData
from curvepost.train.train_processor import TrainProcessor

# 곡선 시점·종점(완화곡선 SP/PS, 원곡선 BC/EC)에는 반경(R) 표지 이미지를 만든다
RADIUS_PLATE_TYPES = ('SP', 'PS', 'BC', 'EC')


class TrainLineProcessorWrapper:
    """일반·준고속·고속철도 곡선표

    Args:
        station_plate: 곡선 종류별 측점 표지판 이미지(``{IP}_{종류}.png``)를 AI 템플릿으로 만들지 여부.
            준고속·고속철도 오브젝트는 ``SP.png`` 등 이 이미지를 텍스처로 쓰므로 True.
            일반철도 오브젝트는 ``curve.png``(고정)와 ``R.png``(반경)만 쓰므로 False.
    """
    def __init__(self, source_directory, work_directory, station_plate=True):
        self.source_directory = source_directory
        self.work_directory = work_directory
        self.station_plate = station_plate
        self.trainprocessor = TrainProcessor(source_directory, work_directory) if station_plate else None
        self.spiral_processor = SpiralProcessor(source_directory, work_directory)

    def process(self, ip, design_type, sign_type, station_text, img_f_name, openfile_name, structure, pole=0.0):
        """design_type: 템플릿을 고른 주요점, sign_type: 표지판(AI 템플릿)에 표시할 주요점"""
        if self.station_plate:
            self._draw_station_plate(sign_type, station_text, format_cant(ip.cant), img_f_name)
        if design_type in RADIUS_PLATE_TYPES:
            self.spiral_processor.process(ip.radius, img_f_name, structure)
        return CurveOutputService.copy_and_export(self.source_directory, self.work_directory,
                                                  openfile_name, img_f_name, design_type, ip.radius, pole=pole)

    def _draw_station_plate(self, curvetype, station_text, cant_text, img_f_name):
        tpd = TrainPostData(curvetype=curvetype, station=station_text, cant=cant_text, filename=img_f_name)
        doc = self.trainprocessor.process(tpd)
        try:
            TrainOutputManager.export_png(doc, img_f_name, self.work_directory)
        finally:
            doc.close()
