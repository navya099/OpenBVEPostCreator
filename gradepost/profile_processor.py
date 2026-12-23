from dxf_manager.replacer import DXFReplacer
from gradepost.normal_post_processor import NormalGradePostCreator
from gradepost.pitch_util import get_vcurve_lines, format_grade
from gradepost.tunnel_grade_post_creator import TunnelPitchCreator
from infrastructure.csvmanager import CSVManager
from infrastructure.dxftoimg import DXF2IMG
from infrastructure.structuresystem import StructureProcessor
from model.grade.vip_object_data import VIPObjectDATA
from model.sign import Sign
from model.grade.vipdata import VIPdata
from common.common_utils import format_station_km
from common.stationmanager import StationMapper
import os

from common.bve_syntax import object_folder_from

class ProfileProcessor:
    """프로파일 처리기
    Attributes:
        source_directory: 소스 폴더
        work_directory: 작업 폴더
        target_directory: 대상 폴더
        al_type: 선로 종류(일반철도, 도시철도, 고속철도, 준고속철도)
        offset: 구조물별 오프셋 딕셔너리
        log: 로그
    """
    def __init__(self, source_directory, work_directory, target_directory, al_type, offset, start_idx, log):
        self.source_directory = source_directory
        self.work_directory = work_directory
        self.target_directory = target_directory
        self.al_type = al_type
        self.offset = offset
        self.start_idx = start_idx
        self.log = log

    def build(self, start: float, end: float, vipdats: list[VIPdata], structure_processor: StructureProcessor,
              stations: StationMapper = StationMapper()) -> list[VIPObjectDATA]:
        """주어진 구간 정보를 처리하여 이미지 및 CSV 생성 (plan + render)"""
        return self.render(self.plan(start, end, vipdats, structure_processor, stations))

    def plan(self, start: float, end: float, vipdats: list[VIPdata], structure_processor: StructureProcessor,
             stations: StationMapper = StationMapper()) -> list[Sign]:
        """설치할 기울기표 목록 (파일을 만들지 않는다)
        Arguments:
            start: 시작 측점 (설계)
            end: 끝 측점 (설계)
            vipdats: vip데이터 리스트 (설계측점 순)
            structure_processor: 구조물 프로세서
            stations: 설계 → 표지판(운영) 변환. 위치는 설계측점 그대로, 표지판 내용(측점 글자, BVC/EVC 이름,
                기울기 부호, 구배거리 방향)은 운영 방향 기준. 템플릿 CSV는 설계 기준 주요점으로 고른다.
        Returns:
            표지판 목록
            """
        signs = []
        for i, vip in enumerate(vipdats):
            self.log(f"VIP {vip.VIPNO} 처리 중... ({i + 1}/{len(vipdats)})")
            if not start <= vip.VIP_STA <= end:
                self.log("범위를 벗어났습니다. 해당 구간은 건너뜁니다.")
                continue
            lines = get_vcurve_lines(vip)
            if not lines:
                continue

            # 운영 방향 기울기 (진입, 진출)
            prev_slope, next_slope = stations.slopes(vip.prev_slope, vip.next_slope)
            # 일반철도 기울기표용 구배거리: 운영 방향으로 다음 VIP까지 (역방향이면 설계상 이전 VIP)
            current_distance = self._distance_to_next_vip(vipdats, i, stations.is_reverse)

            for design_key, value in lines:
                key = stations.vip_type(design_key)
                current_structure = structure_processor.define_bridge_tunnel_at_station(
                    stations.structure_station(value))
                signs.append(Sign('기울기표', station=value, label_station=stations.label(value), point=key,
                                  design_point=design_key, no=vip.VIPNO, structure=current_structure,
                                  params={'vip': vip, 'prev_slope': prev_slope, 'next_slope': next_slope,
                                          'distance': current_distance}))
        return signs

    def render(self, signs: list[Sign]) -> list[VIPObjectDATA]:
        """기울기표 목록 → 이미지·오브젝트 CSV 생성, .freeobj 구문용 데이터 반환"""
        objects = []
        object_folder = object_folder_from(self.target_directory)
        for object_index, sign in enumerate(signs, self.start_idx):
            p = sign.params
            vip, key, design_key, current_structure = p['vip'], sign.point, sign.design_point, sign.structure
            if key == 'VIP':  # vip만 별도처리
                self.process_vertical(vip, p['distance'], key, current_structure, p['next_slope'])
            self.process_verticulcurve(vip, key, sign.label_station, p['prev_slope'], p['next_slope'])

            img_f_name = sign.name
            openfile_name = sign.template
            CSVManager.copy_and_export_csv(
                open_filename=openfile_name,
                output_filename=img_f_name,
                source_directory=self.source_directory,
                work_directory=self.work_directory,
                pole=sign.pole,
                replacements={
                    f'LoadTexture, {design_key}.png,': f'LoadTexture, {img_f_name}.png,',
                    # 일반/준고속/도시철도 VIP 오브젝트의 기울기표 텍스처 (process_vertical에서 생성)
                    f'LoadTexture, {design_key}_기울기표.png,': f'LoadTexture, {img_f_name}_기울기표.png,',
                }
                )

            objects.append(
                VIPObjectDATA(
                    no=vip.VIPNO,
                    vcurve_type=key,
                    structure=current_structure,
                    station=sign.station,
                    object_index=object_index,
                    filename=img_f_name,
                    object_path=object_folder,
                    offset=sign.offset(self.offset),
                    sub_offset=sign.offset(self.offset, 'sub'),
                    rotation=0
                )
            )
        return objects

    @staticmethod
    def _distance_to_next_vip(vipdats: list[VIPdata], i: int, reverse: bool) -> float:
        """운영 방향으로 다음 VIP까지의 거리 (없으면 0)"""
        if reverse:
            return vipdats[i].VIP_STA - vipdats[i - 1].VIP_STA if i > 0 else 0
        return vipdats[i + 1].VIP_STA - vipdats[i].VIP_STA if i < len(vipdats) - 1 else 0

    def process_vertical(self, vip: VIPdata, current_distance: float, pitchtype: str, structure: str,
                         current_grade: float):
        """종곡선 없는 일간구간 처리용 메서드
        Arguments:
            vip: VIP객체
            current_distance: 운영 방향으로 다음 VIP까지의 거리
            pitchtype: VIP타입(BVC,VIP,EVC)
            structure: 구조물
            current_grade: 운영 방향 VIP 이후 기울기
        """

        if self.al_type == '고속철도':
            return
        grade_post_generator = NormalGradePostCreator(self.work_directory)
        tunnel_post_generator = TunnelPitchCreator(self.work_directory)
        converter = DXF2IMG()

        filename = 'BVC-수정됨.dxf'

        img_text2 = format_grade(current_grade)  # 기울기표 구배문자
        img_text3 = f'{int(current_distance)}'  # 기울기표 거리문자
        img_f_name2 = f'VIP{vip.VIPNO}_{pitchtype}_기울기표'  # 기울기표 파일명

        final_output_image = os.path.join(self.work_directory, img_f_name2 + '.png')

        if structure == '터널' or self.al_type == '도시철도':
            tunnel_post_generator.create_tunnel_pitch_image(filename, img_text2)
            modifed_path = os.path.join(self.work_directory, filename)
            output_paths = converter.convert_dxf2img([modifed_path], img_format='.png')
            if output_paths:
                converter.trim_and_resize_image(output_paths[0], final_output_image, target_size=(320, 200))
        else:
            grade_post_generator.create_grade_post(img_text2, img_text3, img_f_name2, (0, 0, 0), '좌')

    def process_verticulcurve(self, vipdata: VIPdata, viptype: str, current_sta: float,
                              prev_slope: float, next_slope: float):
        """종곡선구간 처리용 메서드
        Arguments:
            vipdata: VIP객체
            viptype: 표지판 VIP타입(BVC,VIP,EVC) — 운영 방향 기준
            current_sta: 표지판에 적을 측점 (운영측점)
            prev_slope, next_slope: 운영 방향 진입/진출 기울기
        """
        if self.al_type in ['일반철도', '도시철도']:
            #일반철도 도시철도는 종곡선 X
            return
        converter = DXF2IMG()
        if viptype == 'BVC':
            grade_text = format_grade(prev_slope)
        elif viptype in ('VIP', 'EVC'):
            grade_text = format_grade(next_slope)
        else:
            grade_text = ''

        station_text = f'{format_station_km(current_sta)}'

        img_f_name = f'VIP{vipdata.VIPNO}_{viptype}'
        r = str(int(vipdata.vradius))

        file_path = os.path.join(self.source_directory, f'{viptype}.dxf')
        final_output_image = os.path.join(self.work_directory, img_f_name + '.png')

        modifed_path = os.path.join(self.work_directory, 'BVC-수정됨.dxf')
        DXFReplacer.replace_text_in_dxf(file_path, modifed_path, station_text, grade_text, vipdata.seg, r)

        output_paths = converter.convert_dxf2img([modifed_path], img_format='.png')
        if output_paths:
            converter.trim_and_resize_image(output_paths[0], final_output_image, target_size=(320, 200))
