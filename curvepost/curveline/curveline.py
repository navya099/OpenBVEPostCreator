from curvepost.metro.wrapper import CityLineProcessorWrapper
from curvepost.train.wrapper import TrainLineProcessorWrapper


class CurveLineProcessor:
    def __init__(self, source_directory, work_directory, al_type, log):
        self.al_type = al_type
        self.log = log
        self.cityline = CityLineProcessorWrapper(source_directory, work_directory)
        # 일반철도 곡선표는 고정 텍스처(curve.png)와 반경 이미지만 쓰므로 AI 측점 표지판을 만들지 않는다
        self.trainline = TrainLineProcessorWrapper(source_directory, work_directory,
                                                   station_plate=al_type != '일반철도')

    def process(self, ip, design_type, sign_type, station_text, img_f_name, openfile_name, structure, speed, pole=0.0):
        """design_type: 설계 방향 주요점(템플릿·완화곡선장 기준), sign_type: 표지판에 표시할 주요점"""
        if self.al_type == '도시철도':
            return self.cityline.process(ip, design_type, sign_type, img_f_name, openfile_name, structure, speed, pole)
        return self.trainline.process(ip, design_type, sign_type, station_text, img_f_name, openfile_name, structure, pole)
