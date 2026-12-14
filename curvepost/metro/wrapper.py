from curvepost.curveline.output_service import CurveOutputService
from curvepost.metro.curve_calc import needs_speed_limit, transition_length
from curvepost.metro.metro_processor import CityLineProcess
from infrastructure.csvmanager import CSVManager
import os

class CityLineProcessorWrapper:
    def __init__(self, source_directory, work_directory):
        self.source_directory = source_directory
        self.work_directory = work_directory

    def process(self, ip, curvetype, img_f_name, openfile_name, structure, speed):
        tcl = transition_length(ip, curvetype)
        citylineprocess = CityLineProcess(curvetype, ip.radius, ip.cant, tcl,
                                          img_f_name, self.source_directory, self.work_directory)
        citylineprocess.process()
        output_file = CurveOutputService.copy_and_export(self.source_directory, self.work_directory,
                                                         openfile_name, img_f_name, curvetype, ip.radius)
        if needs_speed_limit(curvetype, speed):
            add_file = os.path.join(self.source_directory, f'속도제한표-{structure}용.csv')
            CSVManager.insert_other_text(output_file, add_file)
        return output_file
