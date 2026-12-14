import os

from curvepost.curveline.output_service import CurveOutputService
from curvepost.metro.curve_calc import needs_speed_limit, transition_length
from curvepost.metro.metro_processor import CityLineProcess


class CityLineProcessorWrapper:
    def __init__(self, source_directory, work_directory):
        self.source_directory = source_directory
        self.work_directory = work_directory

    def process(self, ip, curvetype, img_f_name, openfile_name, structure, speed):
        tcl = transition_length(ip, curvetype)
        citylineprocess = CityLineProcess(curvetype, ip.radius, ip.cant, tcl,
                                          img_f_name, self.source_directory, self.work_directory)
        citylineprocess.process()

        # 속도제한표 오브젝트는 곡선표 CSV 뒤에 붙인다.
        # 붙인 부분의 'R.png'도 생성된 속도제한표 이미지 이름으로 바뀌도록 치환 전에 합친다.
        append_files = ()
        if needs_speed_limit(curvetype, speed):
            append_files = (os.path.join(self.source_directory, f'속도제한표-{structure}용.csv'),)
        return CurveOutputService.copy_and_export(self.source_directory, self.work_directory,
                                                  openfile_name, img_f_name, curvetype, ip.radius,
                                                  append_files=append_files)
