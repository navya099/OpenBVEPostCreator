from common.bve_syntax import object_folder_from
from common.common_utils import format_station_km
from curvepost.curve_data_filter import CurveDataFilter
from curvepost.curve_util import cal_speed
from curvepost.curveline.curveline import CurveLineProcessor
from curvepost.curveline.object_factory import CurveObjectFactory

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

    def build(self, start, end, ipdatas, structure_processor, brokenchain=0.0):
        """곡선표 오브젝트 생성

        start/end/IP 측점은 설계측점. 위치는 설계측점 그대로 쓰고,
        표지판 글자와 구조물 판정은 운영측점(설계 + 파정)으로 한다.
        """
        object_index = self.start_idx
        objects = []
        object_folder = object_folder_from(self.target_directory)

        valid_ips = self.filter.filter(ipdatas, start, end)
        for ip, lines in valid_ips:
            for curvetype, station in lines:
                label_station = station + brokenchain
                structure = structure_processor.define_bridge_tunnel_at_station(label_station)
                if not self.installs_in(structure):
                    self.log(f"IP{ip.IPNO} {curvetype}: {self.al_type}는 {structure} 구간에 곡선표를 설치하지 않습니다.")
                    continue
                station_text = format_station_km(label_station)
                img_f_name = f'IP{ip.IPNO}_{curvetype}'
                openfile_name = f'{curvetype}_{structure}용'
                speed = int(cal_speed(ip.radius))

                self.processor.process(ip, curvetype, station_text, img_f_name, openfile_name, structure, speed)

                csvobject = self.factory.create(ip, curvetype, structure, station, object_index,
                                                img_f_name, object_folder, speed)
                objects.append(csvobject)
                object_index += 1
        return objects
