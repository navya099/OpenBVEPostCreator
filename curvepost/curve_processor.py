from common.bve_syntax import object_folder_from
from common.common_utils import format_station_km
from common.stationmanager import StationMapper
from curvepost.curve_data_filter import CurveDataFilter
from curvepost.curve_util import cal_speed
from curvepost.curveline.curveline import CurveLineProcessor
from curvepost.curveline.object_factory import CurveObjectFactory
from infrastructure.csvmanager import CSVManager

# 노선 종류별로 곡선표를 설치하지 않는 구조물
NO_CURVE_POST_STRUCTURES = {'일반철도': ('터널',)}


class CurveProcessor:
    def __init__(self, source_directory, work_directory, target_directory, al_type, offset, start_idx, log):
        self.source_directory = source_directory
        self.work_directory = work_directory
        self.target_directory = target_directory
        self.al_type = al_type
        self.offset = offset
        self.start_idx = start_idx
        self.log = log

        self.filter = CurveDataFilter(log)
        self.processor = CurveLineProcessor(source_directory, work_directory, al_type, log)
        self.factory = CurveObjectFactory(offset)

    def installs_in(self, structure) -> bool:
        """구조물 구간에 곡선표를 설치하는지 (일반철도는 터널 구간에 곡선표를 두지 않는다)"""
        return structure not in NO_CURVE_POST_STRUCTURES.get(self.al_type, ())

    def build(self, start, end, ipdatas, structure_processor, stations: StationMapper = StationMapper()):
        """곡선표 오브젝트 생성

        start/end/IP 측점은 설계측점. 위치는 설계측점 그대로 쓰고,
        표지판 내용(측점 글자, 주요점 이름)은 stations 로 운영 기준으로 바꾼다.
        오브젝트 형상(템플릿 CSV)은 그 자리에 서는 표지이므로 설계 기준 주요점으로 고른다.
        """
        object_index = self.start_idx
        objects = []
        object_folder = object_folder_from(self.target_directory)

        valid_ips = self.filter.filter(ipdatas, start, end)
        for ip, lines in valid_ips:
            for design_type, station in lines:
                sign_type = stations.curve_type(design_type)
                structure = structure_processor.define_bridge_tunnel_at_station(stations.structure_station(station))
                if not self.installs_in(structure):
                    self.log(f"IP{ip.IPNO} {sign_type}: {self.al_type}는 {structure} 구간에 곡선표를 설치하지 않습니다.")
                    continue
                station_text = format_station_km(stations.label(station))
                img_f_name = f'IP{ip.IPNO}_{sign_type}'
                openfile_name = f'{design_type}_{structure}용'
                speed = int(cal_speed(ip.radius))

                self.processor.process(ip, design_type, sign_type, station_text, img_f_name, openfile_name,
                                       structure, speed)

                placement = CSVManager.template_placement(self.source_directory, openfile_name)
                csvobject = self.factory.create(ip, sign_type, structure, station, object_index,
                                                img_f_name, object_folder, speed, placement)
                objects.append(csvobject)
                object_index += 1
        return objects
