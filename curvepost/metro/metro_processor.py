from curvepost.metro.curve_calc import CurveCalculator, needs_speed_limit, to_metro_curve_type
from curvepost.metro.dxf_modifier import DXFModifier
from curvepost.metro.img_con import ImageConverter
import os

class CityLineProcess:
    """도시철도용 곡선표 처리기

    Attributes:
        curve_type: 곡선 주요점 (SP, PC, CP, PS, BC, EC)
        radius: 곡선반경
        cant: 캔트 (0이면 계산값 사용)
        tcl: 완화곡선장 (SP/PS 외에는 None)
        img_f_name: 이미지 이름
        source_directory: 소스 디렉터리
        work_directory: 작업 디렉터리
    """
    def __init__(self, curve_type, radius, cant, tcl,
                 img_f_name, source_directory, work_directory):
        self.curve_type = curve_type
        self.radius = radius
        self.cant = cant
        self.tcl = tcl
        self.img_f_name = img_f_name
        self.source_directory = source_directory
        self.work_directory = work_directory

        self.calculator = CurveCalculator()
        self.modifier = DXFModifier()
        self.converter = ImageConverter()

    def process(self):
        speed = self.calculator.cal_speed(self.radius)
        cant_val = self.calculator.cal_cant(speed, self.radius, self.cant)
        slack_val = self.calculator.cal_slack(self.radius)
        metro_type = to_metro_curve_type(self.curve_type)
        tcl_text = f'TCL={self.tcl}' if self.tcl is not None else ''

        # 곡선표: DXF 수정 → 이미지 변환
        file_path = os.path.join(self.source_directory, '곡선표.dxf')
        modified_path = os.path.join(self.work_directory, '곡선표-수정됨.dxf')
        if self.modifier.modify_curve_dxf(file_path, modified_path, metro_type,
                                          f'R={int(self.radius)}', f'C={int(cant_val)}',
                                          f'S={int(slack_val)}', tcl_text):
            self.converter.convert_and_resize(modified_path,
                                              os.path.join(self.work_directory, self.img_f_name + '.png'),
                                              (300, 210))
        # 속도제한표
        if needs_speed_limit(self.curve_type, speed):
            speedfile_path = os.path.join(self.source_directory, '속도제한표.dxf')
            modified_speedfile_path = os.path.join(self.work_directory, '속도제한표-수정됨.dxf')
            if self.modifier.modify_speed_limit_dxf(speedfile_path, modified_speedfile_path,
                                                    self.radius, int(speed)):
                self.converter.convert_and_resize(modified_speedfile_path,
                                                  os.path.join(self.work_directory,
                                                               f'{self.img_f_name}_{int(self.radius)}.png'),
                                                  (200, 200))
